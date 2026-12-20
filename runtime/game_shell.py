"""Host-owned system controls; package bytes on disk remain immutable."""
import re

TAG = '<script src="/runtime/core/handheld-embed.js"></script><script src="/runtime/core/preferences.js"></script><script data-cubby-controller src="/runtime/core/host-osd.js"></script><script data-handheld-system src="/runtime/core/game-shell.js"></script><script data-cubby-link src="/runtime/core/link.js"></script><script data-cubby-profile src="/runtime/core/profiles.js"></script>'


# The launch splash (see hub.js splash()): painted before any game script loads, from the cover the hub chose. It
# fades two frames after the game first draws to a canvas on the page (its own picture is up), or after 10 s.
SPLASH = ('<style>#cubby-splash{position:fixed;inset:0;z-index:2147483647;background:#1a1420 center/cover no-repeat;'
          'pointer-events:none;transition:opacity .2s}#cubby-splash::after{content:\'\';position:absolute;left:50%;bottom:9%;width:40px;height:40px;margin-left:-26px;border:6px solid rgba(255,255,255,.35);border-top-color:#fff;border-radius:50%;background:rgba(20,16,32,.55);box-shadow:0 0 0 4px rgba(20,16,32,.55);filter:drop-shadow(0 2px 3px rgba(0,0,0,.6));animation:cubby-spin .8s linear infinite}@keyframes cubby-spin{to{transform:rotate(360deg)}}</style>'
          '<script>(function(){var u;try{u=sessionStorage.getItem("cubby:splash");sessionStorage.removeItem("cubby:splash")}catch(e){}'
          'if(!u||!/^(\\/(?:games|media)\\/|data:image\\/jpeg;base64,)/.test(u)||!window.CanvasRenderingContext2D)return;'
          'var d=document.createElement("div");d.id="cubby-splash";d.style.backgroundImage="url(\\""+u.replace(/["\\\\]/g,"")+"\\")";'
          'document.documentElement.appendChild(d);var P=CanvasRenderingContext2D.prototype,M=["drawImage","fillRect","putImageData"],O={},gone=0;'
          'function restore(){M.forEach(function(m){P[m]=O[m]})}'
          'function hide(){if(gone)return;gone=1;restore();d.style.opacity="0";setTimeout(function(){d.remove()},250)}'
          'M.forEach(function(m){O[m]=P[m];P[m]=function(){var c=this.canvas;if(c&&c.isConnected&&c.width>=100){restore();'
          'requestAnimationFrame(function(){requestAnimationFrame(hide)})}return O[m].apply(this,arguments)}});'
          'setTimeout(hide,10000)})()</script>')


def inject(content):
    text = content.decode('utf-8')
    if TAG in text:
        return content
    match = re.search(r'<!doctype[^>]*>', text, re.IGNORECASE)
    at = match.end() if match else 0
    return (text[:at] + SPLASH + TAG + text[at:]).encode('utf-8')
