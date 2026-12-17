import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from rocknix import devices

FOX, LEX = '25d4b11a816f1fe2f009b02988118e01', 'b6730f65b51cba0d38974cfbfde7d7c4'
PEER = 'fe80::80ba:1cff:fe92:78b1'  # every unit has the same one: the link tells them apart


def sysfs(root, links):
    """A /sys with one USB device per link: (link, vendor, product, serial)."""
    for index, (link, vendor, product, serial) in enumerate(links):
        usb = root / 'devices/usb1' / ('1-%d' % index)
        (usb / ('1-%d:1.0' % index)).mkdir(parents=True)
        for name, value in (('idVendor', vendor), ('idProduct', product), ('serial', serial)):
            (usb / name).write_text(value + '\n')
        net = root / 'class/net' / link
        net.mkdir(parents=True)
        (net / 'device').symlink_to(usb / ('1-%d:1.0' % index))
    return root


class Units:
    """Two units on two links. Each answers on its own doors and says who it is."""
    def __init__(self, said=None, doors=None, neighbours=True):
        self.said = said or {
            'usb0': dict(usb_serial=FOX, version='0.61.0', serial=None, name=None, players=['Fox', 'Lex', 'Dad'], hostname='stock'),
            'usb1': dict(usb_serial=LEX, version='0.61.0', serial='CB-0123456789AB', name="Lex's Buddy", players=['Lex', 'Dad', 'Fox'], hostname='cubby-0123456789ab')}
        self.doors = doors or {'usb0': {2223, 2222}, 'usb1': {22}}
        self.neighbours, self.calls = neighbours, []

    def __call__(self, command, **options):
        self.calls.append(command)
        done = lambda code=0, out='': subprocess.CompletedProcess(command, code, out, '')
        if command[0] == 'ip':
            return done(0, PEER + ' lladdr 82:ba:1c:92:78:b1 REACHABLE\n' if self.neighbours else 'fe80::1 FAILED\n')
        if command[0] == 'ping':
            self.neighbours = True
            return done()
        link = next(part for part in command if part.startswith('root@')).split('%')[1]
        port = int(command[command.index('-p') + 1])
        if port not in self.doors[link]:
            return done(255)
        return done(0, json.dumps(self.said[link]) + '\n') if command[-1] == 'python3 -I -' else done(0)


class DevicesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sys = sysfs(self.root / 'sys', [('usb0', '1d6b', '0104', FOX), ('usb1', '1d6b', '0104', LEX), ('eth9', '0bda', '8153', 'dongle')])
        patch = mock.patch.object(devices, 'CONFIG', self.root / 'config')
        self.assertFalse((self.root / 'sys/class/net/lo').exists())
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_cubby_links_are_listed_each_with_its_usb_serial(self):
        self.assertEqual(devices.usb_links(self.sys), [{'link': 'usb0', 'usb_serial': FOX}, {'link': 'usb1', 'usb_serial': LEX}])

    def test_each_unit_is_reached_over_its_own_link_and_tried_door_by_door(self):
        run = Units()
        fox, lex = devices.discover('/key', self.sys, run)
        self.assertEqual((fox['link'], fox['address'], fox['port'], fox['doors']), ('usb0', PEER, 2223, [2223, 2222]))
        self.assertEqual((lex['link'], lex['port'], lex['doors'], lex['name'], lex['serial']), ('usb1', 22, [22], "Lex's Buddy", 'CB-0123456789AB'))
        targets = {part for command in run.calls for part in command if part.startswith('root@')}
        self.assertEqual(targets, {'root@%s%%usb0' % PEER, 'root@%s%%usb1' % PEER})
        # Host keys are pinned per unit and door: the address is the same for all of them.
        aliases = {part for command in run.calls for part in command if part.startswith('HostKeyAlias=')}
        self.assertIn('HostKeyAlias=cubby-%s-2223' % FOX, aliases)
        self.assertIn('HostKeyAlias=cubby-%s-22' % LEX, aliases)
        self.assertTrue(all('StrictHostKeyChecking=accept-new' in command for command in run.calls if command[0] == 'ssh'))

    def test_a_unit_that_reports_another_serial_is_not_believed(self):
        run = Units()
        run.said['usb1'] = dict(run.said['usb0'])  # the first unit answering on the second link
        _, lex = devices.discover('/key', self.sys, run)
        self.assertFalse(lex['reached'])
        self.assertIsNone(lex.get('players'))
        self.assertIn('another unit', lex['error'])
        self.assertIn('(no answer)', devices.table([lex]))

    def test_a_silent_link_is_asked_once_and_then_reported(self):
        run = Units(neighbours=False)
        self.assertEqual(devices.peer_address('usb0', run), PEER)
        self.assertEqual([command[0] for command in run.calls], ['ip', 'ping', 'ip'])
        silent = lambda command, **options: subprocess.CompletedProcess(command, 0, '', '')
        units = devices.discover('/key', self.sys, silent)
        self.assertEqual([unit['reached'] for unit in units], [False, False])
        self.assertIn('nothing answers', units[0]['error'])

    def test_a_name_means_the_unit_it_is_then_whose_it_is_then_who_plays_on_it(self):
        units = devices.discover('/key', self.sys, Units())
        fox, lex = units
        for who, unit in (('lex', lex), ('Fox', fox), ("lex's b", lex), ('CB-0123', lex), ('usb0', fox), ('25d4', fox), ('cubby-0123456789ab', lex)):
            self.assertIs(devices.resolve(units, who), unit, who)
        with self.assertRaisesRegex(LookupError, 'more than one'):
            devices.resolve(units, 'dad')
        with self.assertRaisesRegex(LookupError, 'No plugged-in Cubby is called'):
            devices.resolve(units, 'nobody')
        with self.assertRaisesRegex(LookupError, 'say which'):
            devices.resolve(units)
        self.assertIs(devices.resolve([lex]), lex)
        with self.assertRaisesRegex(LookupError, 'No Cubby is plugged in'):
            devices.resolve([])

    def test_the_list_names_units_by_name_then_owner_and_shows_their_doors(self):
        text = devices.table(devices.discover('/key', self.sys, Units()))
        lines = text.splitlines()
        self.assertEqual(lines[0].split(), ['NAME', 'SERIAL', 'VERSION', 'PLAYERS', 'LINK', 'DOORS'])
        self.assertRegex(lines[1], r"^Fox's \(unnamed\)\s+usb 25d4b11a\s+0\.61\.0\s+Fox, Lex, Dad\s+usb0\s+2223 2222$")
        self.assertRegex(lines[2], r"^Lex's Buddy\s+CB-0123456789AB\s+0\.61\.0\s+Lex, Dad, Fox\s+usb1\s+22$")

    def test_ssh_runs_one_command_on_the_named_unit_and_refuses_a_name_that_fits_two(self):
        run, printed = Units(), []
        self.assertEqual(devices.main(['--identity', '/key', 'ssh', 'lex', '--', 'uptime'], run=run, out=printed.append, sysfs=self.sys), 0)
        last = run.calls[-1]
        self.assertEqual(last[-2:], ['root@%s%%usb1' % PEER, 'uptime'])
        self.assertEqual(last[last.index('-p') + 1], '22')
        self.assertEqual(devices.main(['--identity', '/key', 'ssh', 'dad'], run=run, out=printed.append, sysfs=self.sys), 2)
        self.assertEqual(devices.main(['--identity', '/key', '--json'], run=run, out=printed.append, sysfs=self.sys), 0)
        self.assertEqual([unit['usb_serial'] for unit in json.loads(printed[-1])], [FOX, LEX])

    def test_every_key_in_the_keys_folder_is_offered_so_no_unit_needs_its_key_named(self):
        config = self.root / 'config'
        (config / 'keys').mkdir(parents=True)
        for name in ('identity', 'keys/sp', 'keys/v', 'keys/sp.pub'):
            (config / name).write_text('key')
        (config / 'keys/same').symlink_to(config / 'identity')
        with mock.patch.dict('os.environ', clear=True):
            self.assertEqual(devices.default_identity(), [config / 'identity', config / 'keys/sp', config / 'keys/v'])
            run = Units()
            self.assertEqual(devices.main([], run=run, out=[].append, sysfs=self.sys), 0)
        offered = next(call for call in run.calls if call[0] == 'ssh')
        self.assertEqual([offered[i + 1] for i, part in enumerate(offered) if part == '-i'], [str(config / name) for name in ('identity', 'keys/sp', 'keys/v')])
        with mock.patch.dict('os.environ', {'CUBBY_IDENTITY': str(config / 'keys/v')}, clear=True):
            self.assertEqual(devices.default_identity(), [config / 'keys/v'])


    def test_update_over_the_cable_copies_only_what_the_signed_manifest_names_and_lets_the_unit_decide(self):
        import hashlib, io
        archive = b'platform bytes'
        manifest = {'version': '9.9.9', 'archive': {'url': 'https://example.invalid/v9/platform.zip', 'size': len(archive), 'sha256': hashlib.sha256(archive).hexdigest()}, 'runtime': {'url': None}}
        served = {devices.FEED + 'update.json': json.dumps(manifest).encode(), devices.FEED + 'update.json.sig': b's' * 64, 'https://example.invalid/v9/platform.zip': archive}
        opener = lambda url, timeout: io.BytesIO(served[url])
        version, files = devices.fetch_update(opener)
        self.assertEqual((version, sorted(files)), ('9.9.9', ['platform.zip', 'update.json', 'update.json.sig']))
        served['https://example.invalid/v9/platform.zip'] = b'other bytes!!!'
        with self.assertRaises(ValueError):
            devices.fetch_update(opener)   # not the archive the manifest names: nothing is copied
        served[devices.FEED + 'update.json'] = json.dumps(dict(manifest, runtime={'url': 'https://example.invalid/runtime'})).encode()
        with self.assertRaises(ValueError):
            devices.fetch_update(opener)

        unit = {'usb_serial': FOX, 'address': PEER, 'link': 'usb0', 'port': 2223, 'reached': True, 'version': '9.9.8', 'serial': 'CB-0123456789AB'}
        ran, phases = [], iter(['staged', None, None, 'idle'])
        def run(command, input=None, **options):
            remote = command[-1]; ran.append((remote, input))
            answer = b''
            if remote == 'python3 -I -': answer = json.dumps({'phase': next(phases), 'version': '9.9.9', 'installed': '9.9.8'}).encode()
            if remote == 'python3 -I - status': answer = json.dumps({'phase': 'idle', 'installed': '9.9.9'}).encode()
            return subprocess.CompletedProcess(command, 0, answer, b'')
        said = []
        self.assertTrue(devices.update(unit, '/key', files, '9.9.9', run, said.append, sleep=lambda _: None, find=lambda: [dict(unit)]))
        remotes = [remote for remote, _ in ran]
        self.assertEqual([data for remote, data in ran if remote.startswith('cat > ')], [files['update.json'], files['update.json.sig'], files['platform.zip']])
        self.assertLess(remotes.index('python3 -I -'), remotes.index('python3 -I - apply'))
        self.assertIn('rm -rf /storage/cubby/bench', remotes)
        self.assertEqual(said[-1], 'CB-0123456789AB is on 9.9.9.')
        # A unit whose own updater refuses the update is left as it was, and nothing is applied.
        ran.clear()
        refuse = lambda command, input=None, **options: (ran.append(command[-1]), subprocess.CompletedProcess(command, 0, json.dumps({'phase': 'error'}).encode() if command[-1] == 'python3 -I -' else b'', b''))[1]
        self.assertFalse(devices.update(dict(unit), '/key', files, '9.9.9', refuse, said.append, sleep=lambda _: None))
        self.assertNotIn('python3 -I - apply', ran)
        self.assertTrue(devices.update(dict(unit, version='9.9.9'), '/key', files, '9.9.9', refuse, said.append))

class NoUnitsTest(unittest.TestCase):
    def test_a_computer_with_nothing_plugged_in_says_so(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(devices, 'CONFIG', Path(directory) / 'config'):
            empty, printed = Path(directory) / 'sys', []
            (empty / 'class/net').mkdir(parents=True)
            never = lambda command, **options: self.fail('nothing to reach: %r' % (command,))
            self.assertEqual(devices.main(['--identity', '/key'], run=never, out=printed.append, sysfs=empty), 0)
            self.assertEqual(printed, ['No Cubby is plugged in.'])
            self.assertEqual(devices.main(['--identity', '/key', 'ssh', 'lex'], run=never, out=printed.append, sysfs=empty), 2)


if __name__ == '__main__':
    unittest.main()
