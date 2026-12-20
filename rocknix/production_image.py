#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyfatfs==1.1.0", "setuptools==80.9.0", "pyyaml==6.0.3"]
# ///
"""Build a versioned, audited production image; never writes a physical disk."""
from __future__ import annotations
import argparse
import gzip
import importlib.util
import socket
import stat
import threading
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import struct
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rocknix import image, lean_system, squash_runtime
from rocknix.boot_splash import payload
from rocknix.device.management import valid_keys
from rocknix.device.identity import new_identity, validate_identity
from rocknix.image_profiles import (H700_FIRMWARE_FILES, LEAN_MBR_PARTS,
                                   profile_from_plan, rg34xxsp_boot_config,
                                   DDR3_OVERLAY_SHA256, stock_boot0_memory)
from release_automation import package_version


def digest(data):
    return hashlib.sha256(data).hexdigest()


def public_keys(path):
    if path is None:
        return None
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular public key file')
    text = path.read_text()
    if not valid_keys(text):
        raise ValueError('Expected valid SSH public key, never private credentials')
    return text.encode()


def validate_updater(root):
    """Probe the exact client to be flashed, including healthy error:null replies.

    Both paths that caused this recovery incident fail here before an image
    can be distributed. This is not a substitute for the signed boot-trial tests.
    """
    spec = importlib.util.spec_from_file_location('production_updater', root/'rocknix/updates.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ('rocknix/gamepad.js', 'runtime/native/rg353v/device/management.py'):
        module.app_path(name)
    with tempfile.TemporaryDirectory(prefix='cubby-client-probe-') as directory:
        path = Path(directory)/'socket'
        server = socket.socket(socket.AF_UNIX)
        server.bind(str(path)); server.listen(1); server.settimeout(5)
        def reply():
            try:
                with server.accept()[0] as client:
                    client.recv(4096)
                    client.sendall(b'{"error":null,"phase":"idle"}\n')
            finally:
                server.close()
        thread = threading.Thread(target=reply, daemon=True); thread.start()
        try:
            result = module.HostClient(path).dispatch({'action':'status'})
            if result.get('phase') != 'idle':
                raise ValueError('Updater healthy-status probe failed')
        finally:
            thread.join(timeout=6)


def firmware_pins(lean_bench, system_profile=lean_system.PROFILE):
    if not lean_bench:
        return H700_FIRMWARE_FILES
    spec = lean_system.PROFILES.get(system_profile)
    if spec is None:
        raise ValueError('Missing or invalid lean bench firmware pins')
    return {**H700_FIRMWARE_FILES, 'SYSTEM': spec['system_sha256'],
            'SYSTEM.MD5': spec['sidecar_sha256']}


def validate_system_profile(plan, *, lean_bench):
    # The verifier's caller, not a supplied receipt, opts in to non-stock firmware.
    if not lean_bench:
        if 'system_profile' in plan or 'runtime_profile' in plan:
            raise ValueError('Unexpected system profile; refusing bench image as stock')
        return
    sys_prof = plan.get('system_profile')
    if (plan.get('model') != 'RG34XXSP' or sys_prof not in lean_system.PROFILES
            or plan.get('hardware_validated') is not False
            or any(plan['flash_files'].get(k) != v for k,v in firmware_pins(True, sys_prof).items())):
        raise ValueError('Missing or invalid lean bench firmware pins')
    rt_prof = plan.get('runtime_profile')
    if rt_prof is not None and rt_prof != squash_runtime.RUNTIME_PROFILE:
        raise ValueError('Invalid bench SquashFS runtime profile')


def source_plan(root, expected_version=None, *, model='rg353v', memory=None, panel=None,
                lean_bench=False, system_profile=lean_system.PROFILE, squashfs_rootfs=False):
    if (lean_bench or squashfs_rootfs) and model != 'rg34xxsp':
        raise ValueError('Lean bench profile requires RG34XXSP')
    if squashfs_rootfs and not lean_bench:
        raise ValueError('SquashFS runtime image requires --lean-system bench mode')
    if lean_bench and system_profile not in lean_system.PROFILES:
        raise ValueError('Unknown lean bench system profile')
    profile = image.image_profile(model, memory, panel)
    root = Path(root)
    info = image.source_provenance(root)
    if not info['source_commit'] or info['source_dirty'] is not False:
        raise ValueError('Production images require a clean committed source checkout')
    version = package_version(root/'package.json')
    lock = json.loads((root/'package-lock.json').read_text())
    if lock['version'] != version or lock['packages']['']['version'] != version:
        raise ValueError('Product version and lockfile version disagree')
    if expected_version is not None and version != expected_version:
        raise ValueError('Checkout version does not equal requested version')
    validate_updater(root)
    if model == 'rg34xxsp':
        from rocknix.update_release import validate_hardware_source, runtime_spec
        if not (root/'runtime/native/rg353v/hardware.json').is_file():
            raise ValueError('RG34XXSP image requires hardware compatibility declaration')
        validate_hardware_source(root, runtime_spec(root))
    # Read/validate every mandatory file before starting an expensive build.
    app = {name: digest((root/name).read_bytes()) for name in (
        'rocknix/updates.py', 'rocknix/network.py', 'rocknix/gamepad.js',
        'runtime/native/rg353v/boot-screen/boot-screen.py',
        'runtime/native/rg353v/boot-screen/cubby-boot-screen.service')}
    for top in ('runtime', 'rocknix'):
        for path in sorted((root/top).rglob('*')):
            if '__pycache__' in path.parts or path.suffix == '.pyc':
                continue
            if path.is_symlink():
                raise ValueError('Production source contains symlink: '+str(path))
            if path.is_file():
                app[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    app['hosting/catalog.yaml'] = digest((root/'hosting/catalog.yaml').read_bytes())
    app['runtime/version.json'] = digest(json.dumps({'version': version}).encode())
    flash = {'post-sysroot.sh': digest(image.BOOT_HOOK.encode()),
             'cubby-boot-screen/service':digest((root/'runtime/native/rg353v/boot-screen/cubby-boot-screen.service').read_bytes())}
    flash.update({'cubby-splash/'+name: digest(data) for name, data in payload(root).items()})
    for source, target in [('usb-diagnostics-start.sh','cubby-usb-diagnostics/start.sh'),
                           ('usb-diagnostics.py','cubby-usb-diagnostics/status.py'),
                           ('cubby-usb-diagnostics.service','cubby-usb-diagnostics/service'),
                           ('wifi-recovery.py','cubby-wifi-recovery/recover.py'),
                           ('cubby-wifi-recovery.service','cubby-wifi-recovery/service')]:
        flash[target] = digest((root/'rocknix/device'/source).read_bytes())
    for source, target in [('identity.py', 'identity.py'),
                           ('device-identity-start.sh', 'start.sh'),
                           ('cubby-device-identity.service', 'service')]:
        flash['cubby-device-identity/' + target] = digest((root/'rocknix/device'/source).read_bytes())
    if profile['id'] == 'rg34xxsp':
        flash = {name:sha for name,sha in flash.items() if name.startswith(('cubby-device-identity/', 'cubby-splash/', 'cubby-boot-screen/', 'cubby-usb-diagnostics/'))}
        flash.update({'cubby-splash/'+name: digest(data) for name,data in payload(root, model='rg34xxsp').items()})
        flash.update({'post-sysroot.sh':digest(image.boot_hook(profile).encode()),
                      'dtb.img':profile['dtb_sha256'],
                      profile['dtb'].lstrip('/'):profile['dtb_sha256'],
                      **firmware_pins(lean_bench, system_profile)})
        if profile['overlay']:
            flash[profile['overlay'].lstrip('/')] = DDR3_OVERLAY_SHA256
    identity = image.image_update_identity({'version': version, **info})
    release_id = 'image-' + version + '-' + info['source_commit'][:12]
    identity_files = {'cubby/releases/' + release_id + '/image.json': identity,
                      'cubby/updates/record.json': {key: identity[key] for key in ('version', 'sequence')}}
    plan = {'schema':1, 'product':'cubby-arcade', 'model':profile['model'], 'version':version,
            **info, 'rocknix_sha256':profile['rocknix_sha256'],
            'runtime_sha256':image.ROOTFS_SHA256, 'hardware_validated':False,
            'flash_files':flash, 'app_files':app,
            'device_modes':{name.removeprefix('rocknix/device/'): stat.S_IMODE((root/name).stat().st_mode)
                            for name in app if name.startswith('rocknix/device/')},
            'storage_files':{'cubby/updater/coordinator.py':digest((root/'rocknix/updates.py').read_bytes()),
                             'cubby/updater/release-key.pem':digest((root/'rocknix/device/release-key.pem').read_bytes()),
                             **{name: digest(json.dumps(value, sort_keys=True).encode())
                                for name, value in identity_files.items()}}}
    if profile['id'] == 'rg34xxsp':
        plan.update(memory=profile['memory'], panel=profile['panel'], partition_format='mbr',
                    boot_gap_sha256=profile['boot_gap_sha256'])
        # The public image must really contain enabled production trust, not
        # just an updater executable with an unconfigured UI.
        plan['storage_files']['cubby/updater/config.json'] = digest(json.dumps(
            {'feed':image.DEFAULT_UPDATE_FEED, 'public_key':'release-key.pem'}, sort_keys=True).encode())
    if lean_bench:
        plan['system_profile'] = system_profile
    if squashfs_rootfs:
        plan['runtime_profile'] = squash_runtime.RUNTIME_PROFILE
        plan['storage_files']['cubby/releases/' + release_id + '/rootfs/rootfs.sq'] = squash_runtime.SQUASHFS_RUNTIME_SHA256
    return plan


def validate_binding(plan, *, public=False):
    if public and 'cubby-setup/authorized_keys' in plan.get('flash_files', {}):
        raise ValueError('Public image contains provisioned management keys')
    cid = plan.get('device_cid')
    if cid is not None and (not isinstance(cid, str) or not re.fullmatch('[a-f0-9]{32}', cid)):
        raise ValueError('Invalid device CID binding')
    if public and cid is not None:
        raise ValueError('Public image contains a device CID binding')
    if 'network_identity' in plan:
        validate_identity(plan['network_identity'])
        if cid is None:
            raise ValueError('Unbound images must generate network identity on the device')
    elif cid is not None:
        raise ValueError('Bound image lacks audited network identity')
    ids = plan.get('media_identities')
    if ids is not None:
        try:
            profile = profile_from_plan(plan)
            common = {'boot_label', 'storage_label', 'fat_serial', 'storage_uuid'}
            extra = {'disk_guid', 'partition_guids'} if profile['format'] == 'gpt' else {'mbr_disk_signature'}
            if set(ids) != common | extra:
                raise ValueError()
            if (not re.fullmatch(r'CB[A-F0-9]{8}', ids['boot_label'])
                    or not re.fullmatch(r'CS[A-F0-9]{8}', ids['storage_label'])
                    or not re.fullmatch(r'[A-F0-9]{8}', ids['fat_serial'])):
                raise ValueError()
            guids = [ids['storage_uuid']]
            if profile['format'] == 'gpt':
                if len(ids['partition_guids']) != 2:
                    raise ValueError()
                guids += [ids['disk_guid'], *ids['partition_guids']]
            elif (not re.fullmatch('[a-f0-9]{8}', ids['mbr_disk_signature'])
                  or ids['mbr_disk_signature'] == '00000000'):
                raise ValueError()
            if len(set(guids)) != len(guids) or any(str(uuid.UUID(g)) != g for g in guids):
                raise ValueError()
        except (TypeError, KeyError, ValueError, AttributeError) as error:
            raise ValueError('Invalid media identities') from error
        expected = digest(json.dumps(image.media_identity_record(plan), sort_keys=True).encode())
        if plan.get('storage_files', {}).get('cubby/image-provenance/device.json') != expected:
            raise ValueError('Missing or stale audited device identity record')
    elif cid is not None:
        raise ValueError('Bound image lacks media identities')


def bind_plan(plan, device_cid, keys):
    profile = profile_from_plan(plan)
    if profile['id'] == 'rg34xxsp' and device_cid is not None:
        raise ValueError('RG34XXSP is SD-only and does not accept an eMMC CID')
    if device_cid is not None:
        if not keys:
            raise ValueError('Device CID binding requires a management public key')
        if not isinstance(device_cid, str) or not re.fullmatch('[a-f0-9]{32}', device_cid):
            raise ValueError('Invalid device CID binding')
        plan['device_cid'] = device_cid
        plan['network_identity'] = new_identity()
    plan['media_identities'] = image.media_identities(profile['format'])
    if profile['id'] == 'rg34xxsp':
        plan['flash_files']['EXTLINUX/extlinux.conf'] = digest(rg34xxsp_boot_config(profile, plan['media_identities']).encode())
    record = image.media_identity_record(plan)
    plan['storage_files']['cubby/image-provenance/device.json'] = digest(
        json.dumps(record, sort_keys=True).encode())
    validate_binding(plan)
    return plan


def image_name(plan):
    suffix = '-device-' + plan['device_cid'][:12] if plan.get('device_cid') else ''
    profile = profile_from_plan(plan)
    model = profile['model'] + ('-'+profile['memory'].upper()+'-'+profile['panel'].upper() if profile['id'] == 'rg34xxsp' else '')
    if plan.get('system_profile') in lean_system.PROFILES:
        model += '-LEAN-BENCH'
        if plan.get('system_profile') == lean_system.PROFILE_256K:
            model += '-256K'
    if plan.get('runtime_profile') == squash_runtime.RUNTIME_PROFILE:
        model += '-SQRT'
    return f"Cubby-Arcade-{model}-v{plan['version']}-{plan['source_commit'][:12]}{suffix}.img.gz"


def audit_gpt_identities(layout, plan):
    ids = plan['media_identities']
    if (str(uuid.UUID(bytes_le=bytes(layout[1][56:72]))) != ids['disk_guid']
            or [str(uuid.UUID(bytes_le=bytes(layout[2][i*128+16:i*128+32])))
                for i in range(2)] != ids['partition_guids']):
        raise ValueError('GPT media identities differ from build receipt')


def audit_lean_fat(fs):
    bpb = fs.bpb_header
    if (fs.fat_type != fs.FAT_TYPE_FAT32 or bpb['BPB_BytsPerSec'] != 512
            or (bpb['BPB_HiddSec'], bpb['BPB_TotSec32']) != LEAN_MBR_PARTS[0]):
        raise ValueError('Unexpected bench FAT32 geometry')
    # Count usable data clusters, not the reserved entries or FAT padding.
    clusters = (bpb['BPB_TotSec32'] - fs.first_data_sector) // bpb['BPB_SecPerClus']
    if fs.fat[2:2+clusters].count(0) * fs.bytes_per_cluster < 64 * 1024**2:
        raise ValueError('Bench FAT32 requires at least 64 MiB free')


def audit_lean_ext4(superblock):
    # The fsck-checked seed fits in ext4's low 32-bit block counters.
    blocks, reserved, free = struct.unpack_from('<III', superblock, 4)
    log_size = struct.unpack_from('<I', superblock, 24)[0]
    if log_size > 6 or blocks * (1024 << log_size) != LEAN_MBR_PARTS[1][1] * 512:
        raise ValueError('Unexpected bench ext4 geometry')
    if (free - reserved) * (1024 << log_size) < 256 * 1024**2:
        raise ValueError('Bench ext4 requires at least 256 MiB available')


def audit_filesystem_identities(fat, storage, plan):
    ids = plan['media_identities']
    with Path(fat).open('rb') as stream:
        boot = stream.read(512)
    # FAT16/32 place their extended volume records at different offsets.
    offset = 67 if struct.unpack_from('<H', boot, 22)[0] == 0 else 39
    serial = f"{struct.unpack_from('<I', boot, offset)[0]:08X}"
    label = boot[offset+4:offset+15].decode('ascii').rstrip()
    with Path(storage).open('rb') as stream:
        stream.seek(1024); superblock = stream.read(256)
    if (serial != ids['fat_serial'] or label != ids['boot_label']
            or str(uuid.UUID(bytes=superblock[104:120])) != ids['storage_uuid']
            or superblock[120:136].rstrip(b'\0').decode('ascii') != ids['storage_label']):
        raise ValueError('Filesystem media identities differ from build receipt')
    from pyfatfs.PyFatFS import PyFatFS
    with PyFatFS(str(fat), read_only=True) as flash:
        if plan.get('system_profile') in lean_system.PROFILES:
            audit_lean_fat(flash.fs)
            audit_lean_ext4(superblock)
        config = flash.readtext('/EXTLINUX/extlinux.conf')
    append = [line for line in config.splitlines() if re.match(r'^\s*APPEND\s', line, re.I)]
    if not append or any(re.findall(r'\bboot=LABEL=(\S+)', line) != [ids['boot_label']]
                         or re.findall(r'\bdisk=LABEL=(\S+)', line) != [ids['storage_label']]
                         for line in append):
        raise ValueError('Boot filesystem labels differ from build receipt')


def check_hash(actual, expected, name):
    if digest(actual) != expected:
        raise ValueError('Packaged file does not match production manifest: '+name)


def audit_rg34xxsp_flash(flash, profile, *, lean_bench=False, system_profile=lean_system.PROFILE):
    image.validate_rg34xxsp_boot(profile, flash.readbytes('/dtb.img'),
        flash.readbytes(profile['overlay']) if profile['overlay'] else None,
        flash.readtext('/EXTLINUX/extlinux.conf'))
    # Mandatory pins do not disappear when a receipt omits an inventory entry.
    for name, expected in firmware_pins(lean_bench, system_profile).items():
        with flash.openbin('/'+name) as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                raise ValueError('Unexpected pinned RG34XXSP firmware: '+name)


def validate_lean_storage(root_entries):
    if not stat.S_ISREG(root_entries.get('.please_resize_me', 0)):
        raise ValueError('Missing compact STORAGE resize marker')


def audit_partitions(fat, storage, release_id, plan, *, public=False):
    """Read actual constructed filesystems, not just the pre-filesystem source tree."""
    profile = profile_from_plan(plan)
    validate_binding(plan, public=public)
    if 'media_identities' in plan:
        audit_filesystem_identities(fat, storage, plan)
    from pyfatfs.PyFatFS import PyFatFS
    with PyFatFS(str(fat), read_only=True) as flash:
        if public and flash.exists('/cubby-setup/authorized_keys'):
            raise ValueError('Public image contains provisioned management keys')
        for name, expected in plan['flash_files'].items():
            with flash.openbin('/'+name) as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise ValueError('Packaged file does not match production manifest: '+name)
        if profile['id'] == 'rg34xxsp':
            sys_prof = plan.get('system_profile')
            audit_rg34xxsp_flash(flash, profile, lean_bench=sys_prof in lean_system.PROFILES,
                                 system_profile=sys_prof or lean_system.PROFILE)
    def entries(name):
        result = subprocess.run(['debugfs', '-R', 'ls -p '+name, str(storage)],
                                capture_output=True, text=True, check=True)
        diagnostics = [line for line in result.stderr.splitlines()
                       if line.strip() and not re.fullmatch(r'debugfs [0-9][^\r\n]*', line)]
        if diagnostics:
            raise ValueError('Cannot inspect fresh image customer state: '+name)
        found = {}
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            fields = line.split('/')
            if len(fields) < 7 or not fields[1].isdigit() or not re.fullmatch(r'[0-7]{6}', fields[2]):
                raise ValueError('Cannot parse fresh image customer state: '+name)
            if fields[5] not in ('.', '..') and int(fields[1]):
                found[fields[5]] = int(fields[2], 8)
        return found
    image.validate_customer_contents(entries)
    if plan.get('system_profile') in lean_system.PROFILES:
        validate_lean_storage(entries('/'))
    if not stat.S_ISLNK(entries('/cubby').get('current', 0)):
        raise ValueError('Missing active current release symlink')
    result = subprocess.run(['debugfs', '-R', 'stat /cubby/current', str(storage)],
                            capture_output=True, text=True, check=True)
    match = re.search(r'^Fast link dest: "([^"\n]*)"$', result.stdout, re.M)
    if match:
        target = match[1]
    else:
        # ext4 stores long symlinks in data blocks rather than the inode.
        with tempfile.TemporaryDirectory(prefix='cubby-link-audit-') as directory:
            link = Path(directory)/'current'
            subprocess.run(['debugfs', '-R', f'dump /cubby/current "{link}"', str(storage)],
                           capture_output=True, check=True)
            target = link.read_text() if link.is_file() else None
    if target != 'releases/'+release_id:
        raise ValueError('Active current release symlink differs from expected release')
    device_files = {name.removeprefix('rocknix/device/'): expected
                    for name, expected in plan['app_files'].items()
                    if name.startswith('rocknix/device/')}
    modes = plan.get('device_modes', {})
    if set(modes) != set(device_files):
        raise ValueError('Missing or stale active device mode inventory')
    if device_files:
        actual_modes = entries('/cubby/releases/'+release_id+'/device')
        for name, mode in modes.items():
            if (not isinstance(mode, int) or mode < 0 or mode > 0o7777
                    or actual_modes.get(name) != (stat.S_IFREG | mode)):
                raise ValueError('Active device file mode differs: device/'+name)
    with tempfile.TemporaryDirectory(prefix='cubby-image-audit-') as directory:
        destination = Path(directory)/'entry'
        files = {'cubby/releases/'+release_id+'/app/'+name: expected
                 for name, expected in plan['app_files'].items()}
        files.update(plan.get('storage_files', {}))
        # Boot runs this separate copy, not app/rocknix/device. Derive its
        # mandatory hashes from app inventory so storage omissions cannot skip it.
        files.update({'cubby/releases/'+release_id+'/device/'+name: expected
                      for name, expected in device_files.items()})
        for name, expected in files.items():
            destination.unlink(missing_ok=True)
            source = '/'+name
            source_arg = source.replace(chr(34), chr(34)*2)
            destination_arg = str(destination).replace(chr(34), chr(34)*2)
            result = subprocess.run(['debugfs', '-R', f'dump "{source_arg}" "{destination_arg}"', str(storage)],
                                    capture_output=True, text=True, check=True)
            diagnostics = [line for line in result.stderr.splitlines()
                           if line.strip() and not re.fullmatch(r'debugfs [0-9][^\r\n]*', line)]
            if diagnostics or not destination.is_file():
                raise ValueError('Cannot inspect packaged file: '+name)
            check_hash(destination.read_bytes(), expected, name)
        if 'media_identities' in plan:
            destination.unlink(missing_ok=True)
            result = subprocess.run(['debugfs', '-R',
                f'dump /cubby/image-provenance/build.json "{destination}"', str(storage)],
                capture_output=True, text=True, check=True)
            if not destination.is_file():
                raise ValueError('Missing actual build provenance')
            provenance = json.loads(destination.read_text())
            if (provenance.get('system_profile') != plan.get('system_profile')
                    or provenance.get('runtime_profile') != plan.get('runtime_profile')
                    or provenance.get('media_identities') != plan['media_identities']
                    or provenance.get('product_version') != plan['version']
                    or provenance.get('source_commit') != plan['source_commit']):
                raise ValueError('Actual build provenance differs from receipt')
            if profile['id'] == 'rg34xxsp' and (provenance.get('model') != 'RG34XXSP'
                    or provenance.get('memory') != profile['memory']
                    or provenance.get('panel') != profile['panel']
                    or provenance.get('partition_format') != 'mbr'
                    or provenance.get('rocknix_sha256') != profile['rocknix_sha256']):
                raise ValueError('Actual model/memory provenance differs from receipt')


def validate_stock_memory(model, memory, stock_boot_prefix):
    if model != 'rg34xxsp':
        if stock_boot_prefix is not None:
            raise ValueError('Stock boot0 evidence is only supported for RG34XXSP')
        return None
    if stock_boot_prefix is None:
        raise ValueError('RG34XXSP requires saved working stock boot0 evidence (--stock-boot-prefix)')
    path = Path(stock_boot_prefix)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular saved stock boot0 prefix')
    with path.open('rb') as source:
        evidence = stock_boot0_memory(source)
    if evidence['memory'] != memory:
        raise ValueError('Requested memory differs from stock boot0 evidence')
    return evidence


def build(upstream, rootfs, output_directory, *, source_root=ROOT, expected_version=None,
          management_key=None, storage_gib=None, device_cid=None, model='rg353v', memory=None,
          panel=None, stock_boot_prefix=None, lean_system_path=None, squashfs_runtime_path=None):
    lean = lean_system_path is not None
    squash_rt = squashfs_runtime_path is not None
    if squash_rt and not lean:
        raise ValueError('SquashFS runtime image requires --lean-system bench mode')
    system_profile = lean_system.PROFILE
    if lean:
        image.storage_sectors(storage_gib, lean=True)  # Reject overrides before hashing inputs.
        system_profile = lean_system.check_system(lean_system_path)
    if squash_rt:
        squash_runtime.check_squash_runtime(squashfs_runtime_path)
    evidence = validate_stock_memory(model, memory, stock_boot_prefix)
    root = Path(source_root)
    plan = source_plan(root, expected_version, model=model, memory=memory, panel=panel,
                       lean_bench=lean, system_profile=system_profile, squashfs_rootfs=squash_rt)
    original_plan = json.loads(json.dumps(plan))
    if evidence is not None:
        plan['stock_boot0'] = evidence
    keys = public_keys(management_key)
    bind_plan(plan, device_cid, keys)
    if keys:
        plan['flash_files'].update({
            'cubby-setup/authorized_keys':digest(keys),
            'cubby-recovery-management/management.py':digest((root/'rocknix/device/management.py').read_bytes()),
            'cubby-recovery-management/service':digest((root/'rocknix/device/cubby-recovery-management.service').read_bytes()),
        })
    # An explicit expected version is a caller freshness check, not a claim that
    # a locally built source is the public stable release or hardware certified.
    destination = Path(output_directory)/image_name(plan)
    sidecar = destination.with_name(destination.name+'.json')
    if sidecar.exists() or sidecar.is_symlink():
        raise ValueError('Refusing existing production manifest')
    image.build(Path(upstream), Path(rootfs), destination, storage_gib,
                source_root=root, source_info={k:plan[k] for k in ('source_commit','source_dirty')},
                production_plan=plan, management_keys=keys, model=model, memory=memory, panel=panel,
                lean_system_path=lean_system_path, squashfs_runtime_path=squashfs_runtime_path)
    with destination.open('rb') as stream:
        plan['image'] = {'filename':destination.name, 'size':destination.stat().st_size,
                         'sha256':hashlib.file_digest(stream,'sha256').hexdigest()}
    # Rechecking catches tracked edits made while constructing the image.
    if source_plan(root, expected_version, model=model, memory=memory, panel=panel,
                   lean_bench=lean, system_profile=system_profile, squashfs_rootfs=squash_rt) != original_plan:
        raise ValueError('Source changed during production image build; do not distribute image')
    with sidecar.open('x') as stream:
        json.dump(plan, stream, indent=2); stream.write('\n')
    return destination


def verify(artifact, manifest, *, expected_version, expected_commit=None, public=False, lean_bench=False):
    """Verify compressed bytes AND filesystems against a selected release manifest.

    The manifest is a local build receipt, not a cryptographic signature. Obtain
    it through the release channel along with its source commit, not from an
    untrusted third party supplying both files.
    """
    artifact, manifest = Path(artifact), Path(manifest)
    if artifact.is_symlink() or not artifact.is_file() or manifest.is_symlink():
        raise ValueError('Expected regular image and manifest files')
    plan = json.loads(manifest.read_text())
    validate_system_profile(plan, lean_bench=lean_bench)
    validate_binding(plan, public=public)
    ids = plan.get('media_identities')
    if 'media_identities' not in plan or (lean_bench and (not isinstance(ids, dict) or not ids)):
        raise ValueError('Image lacks audited media identities; rebuild required')
    if plan['version'] != expected_version or (expected_commit and plan['source_commit'] != expected_commit):
        raise ValueError('Image is not the requested version/commit')
    if plan['source_dirty'] is not False or not plan['source_commit']:
        raise ValueError('Image did not come from clean committed source')
    profile = profile_from_plan(plan)
    if plan['rocknix_sha256'] != profile['rocknix_sha256'] or plan['runtime_sha256'] != image.ROOTFS_SHA256:
        raise ValueError('Unexpected pinned firmware/runtime')
    with artifact.open('rb') as stream:
        actual = hashlib.file_digest(stream,'sha256').hexdigest()
    if artifact.stat().st_size != plan['image']['size'] or actual != plan['image']['sha256']:
        raise ValueError('Image hash/size mismatch')
    with tempfile.TemporaryDirectory(prefix='cubby-production-verify-') as directory:
        import shutil
        root = Path(directory); raw = root/'disk.img'
        with gzip.open(artifact,'rb') as source, raw.open('wb') as destination:
            shutil.copyfileobj(source,destination,8*1024*1024)
        with raw.open('rb') as stream:
            if profile['format'] == 'gpt':
                layout = image.generated_gpt_layout(stream)
            else:
                layout = image.generated_mbr_layout(stream, lean=lean_bench)
                image.audit_boot_prefix(stream, profile)
        if profile['format'] == 'gpt':
            audit_gpt_identities(layout, plan)
        elif layout[0][440:444].hex() != plan['media_identities']['mbr_disk_signature']:
            raise ValueError('MBR disk signature differs from receipt')
        fat, storage = root/'flash.fat', root/'storage.ext4'
        for destination, (start,count) in zip((fat,storage),layout[3]):
            image.copy_range(raw,destination,start*512,count*512)
        image.run('fsck.fat', '-n', str(fat))
        image.run('e2fsck', '-f', '-n', str(storage))
        audit_partitions(fat,storage,'image-'+plan['version']+'-'+plan['source_commit'][:12],plan,public=public)
    return plan


if __name__ == '__main__':
    if len(sys.argv)>1 and sys.argv[1]=='verify':
        parser=argparse.ArgumentParser(description='Verify an existing production image')
        parser.add_argument('verify')
        parser.add_argument('--image',type=Path,required=True)
        parser.add_argument('--manifest',type=Path,required=True)
        parser.add_argument('--expect-version',required=True)
        parser.add_argument('--expect-commit')
        parser.add_argument('--public', action='store_true', help='Reject provisioned device credentials')
        parser.add_argument('--lean-bench', action='store_true', help='Require the pinned compact bench profile, not stock')
        args=parser.parse_args()
        print(json.dumps(verify(args.image,args.manifest,expected_version=args.expect_version,
                               expected_commit=args.expect_commit,public=args.public,lean_bench=args.lean_bench),indent=2))
        sys.exit(0)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rocknix', type=Path, required=True)
    parser.add_argument('--rootfs', type=Path, required=True)
    parser.add_argument('--output-directory', type=Path, required=True)
    parser.add_argument('--expect-version', required=True)
    parser.add_argument('--management-public-key', type=Path)
    layout = parser.add_mutually_exclusive_group()
    layout.add_argument('--storage-gib', type=int, help='Stock only (default: 6 GiB)')
    layout.add_argument('--lean-system', type=Path, help='Opt in to the fixed RG34XXSP bench layout; requires pinned lean SYSTEM')
    parser.add_argument('--model', choices=['rg353v', 'rg34xxsp'], default='rg353v')
    parser.add_argument('--memory', choices=['ddr3', 'ddr4'])
    parser.add_argument('--stock-boot-prefix', type=Path, help='Saved working stock boot0 prefix; required for RG34XXSP')
    parser.add_argument('--panel', choices=['standard', 'v2'])
    parser.add_argument('--squashfs-runtime', type=Path, help='Opt-in pinned SquashFS WPE runtime for --lean-system bench images')
    parser.add_argument('--device-cid', help='Bind provisioned image to this eMMC CID')
    args=parser.parse_args()
    print(build(args.rocknix.resolve(), args.rootfs.resolve(), args.output_directory.absolute(),
                expected_version=args.expect_version, management_key=args.management_public_key,
                storage_gib=args.storage_gib, device_cid=args.device_cid,
                model=args.model, memory=args.memory, panel=args.panel, stock_boot_prefix=args.stock_boot_prefix,
                lean_system_path=args.lean_system, squashfs_runtime_path=args.squashfs_runtime))
