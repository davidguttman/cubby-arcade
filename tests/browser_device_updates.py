#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "pyyaml==6.0.3"]
# ///
"""Adult update controls in an explicit in-memory simulation; no device writes."""
import argparse
import asyncio
from pathlib import Path
WIDTH = 640
import sys
import tempfile
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rocknix.server import State,make_server

class Simulation:
    def __init__(self):self.phase='idle';self.calls=[];self.fail_check=False
    def dispatch(self,body):
        self.calls.append(body['action'])
        if body['action']=='check':
            if self.fail_check: raise ValueError('fixture check failure')
            self.phase='available'
        if body['action']=='download':self.phase='staged'
        if body['action']=='apply':self.phase='trial'
        return {'phase':self.phase,'configured':True}

async def exercise(cdp,origin,adapter,directory):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser=await p.chromium.connect_over_cdp(cdp)
        page=await browser.contexts[0].new_page()
        await page.set_viewport_size({'width':WIDTH,'height':480})
        try:
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            await page.add_init_script("Object.defineProperty(document,'hasFocus',{value:()=>true}); window.fixturePad={id:'Fixture pad',index:0,mapping:'standard',timestamp:0,connected:true,buttons:Array.from({length:16},(_,i)=>({pressed:sessionStorage.getItem('held-fixture')===String(i)})),axes:[0,0]}; localStorage.setItem('cubby:controller-labels:v1',JSON.stringify({[JSON.stringify(['Fixture pad','standard',16,2])]:[1,0,3,2]})); Object.defineProperty(navigator,'getGamepads',{configurable:true,value:()=>[window.fixturePad]});")
            async def button(i, duration=80):
                i={0:1,1:0}.get(i,i)
                await page.evaluate('(i)=>fixturePad.buttons[i].pressed=true',i)
                await page.wait_for_timeout(duration)
                await page.evaluate('(i)=>fixturePad.buttons[i].pressed=false',i)
                await page.wait_for_timeout(80)
            async def answer_gate():
                a,op,b=(await page.locator('.gate-question').inner_text()).removeprefix("What's ").removesuffix('?').split()
                for digit in str(int(a)+int(b) if op=='+' else int(a)*int(b)):
                    await page.locator('.gate-pad').get_by_role('button',name=digit,exact=True).click()
                await page.get_by_role('button',name='Submit answer').click()
            await page.goto(origin+'/adult/updates')
            await page.get_by_text('Cubby is ready.',exact=False).wait_for()
            directory.mkdir(parents=True,exist_ok=True)
            assert await page.locator('#cubby-host-osd').count()==0
            await page.screenshot(path=str(directory/'adult-update-idle.png'))
            await button(0, duration=350)
            assert adapter.calls.count('download')==0,'held Check must not download'
            await page.get_by_text('An update is available.',exact=True).wait_for()
            assert await page.evaluate('document.activeElement.id')=='action'
            await button(0)
            await page.get_by_text('Update verified.',exact=False).wait_for()
            directory.mkdir(parents=True,exist_ok=True)
            await page.screenshot(path=str(directory/'adult-update-staged.png'))
            assert await page.evaluate('document.documentElement.scrollHeight')<=480
            assert await page.evaluate('document.activeElement.id')=='action'
            await button(0)
            await page.get_by_text('Restarting Cubby…',exact=True).wait_for()
            assert adapter.calls.count('apply')==1
            await page.screenshot(path=str(directory/'adult-update-restarting.png'))
            await page.goto(origin+'/adult/updates')
            await page.get_by_role('button',name='Back').click()
            await page.locator('.settings-gate').wait_for()  # This visit never answered the question.
            assert page.url==origin+'/'  # Hub consumed the return marker.
            # Both face buttons held through a navigation drain before acting.
            adapter.phase='idle'
            for physical in [0,1]:
                before=adapter.calls.count('check')
                await page.evaluate('(i)=>sessionStorage.setItem("held-fixture",String(i))',physical)
                await page.goto(origin+'/adult/updates')
                await page.get_by_text('Cubby is ready.',exact=False).wait_for()
                await page.wait_for_timeout(250)
                assert adapter.calls.count('check')==before
                assert page.url.endswith('/adult/updates')
                await page.evaluate('(i)=>{fixturePad.buttons[i].pressed=false;sessionStorage.removeItem("held-fixture")}',physical)
                await page.wait_for_timeout(80)
            # Unconfigured never turns another A press into Back.
            adapter.phase='unconfigured'
            await page.reload()
            await page.get_by_text('Updates are not configured',exact=False).wait_for()
            await button(0)
            assert page.url.endswith('/adult/updates')
            assert await page.evaluate('document.activeElement.id')=='action'
            await page.screenshot(path=str(directory/'adult-update-unconfigured.png'))
            adapter.phase='idle';adapter.fail_check=True
            await page.reload()
            await page.get_by_text('Cubby is ready.',exact=False).wait_for()
            await button(0)
            await page.get_by_text('Update operation unavailable.',exact=False).wait_for()
            await page.wait_for_timeout(1700)
            assert 'up to date' not in await page.locator('#status').inner_text()
            await page.screenshot(path=str(directory/'adult-update-error.png'))
            adapter.fail_check=False
            await button(0)
            await page.get_by_text('An update is available.',exact=True).wait_for()
            # The version sits quietly on the settings tab only.
            await page.route('**/api/version',lambda route:route.fulfill(json={'version':'1.2.3'}))
            await page.goto(origin+'/')
            await page.get_by_role('button',name='options',exact=True).click()
            assert await page.locator('.app-version').count()==0  # Settings stay hidden until answered.
            await answer_gate()
            await page.locator('.app-version').wait_for()
            assert await page.locator('.app-version').inner_text()=='1.2.3'
            await page.wait_for_timeout(400)
            await page.screenshot(path=str(directory/'settings-version.png'))
            await page.get_by_role('button',name='library',exact=True).click()
            assert await page.locator('.app-version').is_hidden()
            await page.unroute('**/api/version')
            # Badge: gear tab and Updates tile, quiet once nothing needs doing.
            adapter.phase='available'
            await page.goto(origin+'/')
            await page.locator('.view-tab.has-notice').wait_for()
            shimmer="getComputedStyle(document.querySelector('.view-tab.has-notice'),'::after').animationName"
            assert await page.evaluate(shimmer)=='notice-shimmer'
            await page.get_by_role('button',name='options',exact=True).click()
            await answer_gate()
            await page.locator('.settings-tile[data-notice].has-notice').wait_for()
            assert await page.locator('.settings-tile.has-notice').count()==1
            await page.wait_for_timeout(400)
            assert await page.evaluate("getComputedStyle(document.querySelector('.settings-tile.has-notice'),'::after').animationName")=='notice-shimmer'
            adapter.phase='idle'
            await page.reload()
            await page.get_by_role('button',name='options',exact=True).wait_for()
            await page.wait_for_timeout(300)
            assert await page.locator('.has-notice').count()==0
            assert not errors,errors
            print(f'Width {WIDTH}: SIMULATION: controller check/download/apply UI verified at {WIDTH}x480; no actual update or device write.')
        finally:await page.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cdp',required=True)
    parser.add_argument('--screenshots',type=Path,required=True);parser.add_argument('--width',type=int,choices=[640,720],default=640);args=parser.parse_args()
    global WIDTH
    WIDTH=args.width
    with tempfile.TemporaryDirectory() as t:
        model=Path(t)/'model';model.write_bytes(b'Anbernic RG-SP\0' if WIDTH==720 else b'Anbernic RG353V\0')
        state=State(Path(__file__).resolve().parents[1],t,model_path=model);adapter=Simulation();state.updater=adapter
        server=make_server(state,0);threading.Thread(target=server.serve_forever,daemon=True).start()
        try:asyncio.run(exercise(args.cdp,'http://127.0.0.1:'+str(server.server_address[1]),adapter,args.screenshots))
        finally:server.shutdown();server.server_close()

if __name__=='__main__':main()
