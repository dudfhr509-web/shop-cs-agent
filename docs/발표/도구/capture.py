"""발표 자료용 화면 캡처 + PDF 내보내기 (헤드리스 Chrome, CDP).

  python -X utf8 docs/발표/도구/capture.py shots [이름,이름]   # 떠 있는 서버(:8000, :5173)의 화면을 docs/발표/캡처/ 에 저장
  python -X utf8 docs/발표/도구/capture.py pdf     # docs/발표/발표자료.html → PDF

- 조회만 한다: 페이지에서 나가는 GET 이 아닌 요청은 모두 차단하고 개수를 출력한다.
- 관리자 로그인 토큰은 루트 .env 의 SEED_PASSWORD 로 한 번 받아 브라우저에만 넣는다(출력·저장 안 함).
"""
import asyncio, base64, json, os, pathlib, shutil, subprocess, sys, tempfile, time, urllib.request

import websockets
from dotenv import load_dotenv

HERE = pathlib.Path(__file__).resolve().parent.parent          # docs/발표
ROOT = HERE.parent.parent
SHOTS = HERE / "캡처"
HTML = HERE / "발표자료.html"
PDF = HERE / "정영록_3주차개인과제_1211.pdf"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 9333
ONLY = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None   # 지정하면 그 이름만 저장
FRONT, API = "http://localhost:5173", "http://localhost:8000"


class Browser:
    def __init__(self):
        self.n, self.waiting, self.blocked = 0, {}, []

    async def __aenter__(self):
        self.profile = tempfile.mkdtemp(prefix="cap")
        self.proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={PORT}",
                                      f"--user-data-dir={self.profile}", "--hide-scrollbars", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        self.ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=2 ** 28)
        self.reader = asyncio.create_task(self._read())
        await self.call("Page.enable")
        return self

    async def __aexit__(self, *exc):
        self.reader.cancel()
        await self.ws.close()
        self.proc.terminate()
        self.proc.wait()
        shutil.rmtree(self.profile, ignore_errors=True)

    async def _send(self, method, params):
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        return self.n

    async def _read(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if m.get("method") == "Fetch.requestPaused":
                p = m["params"]
                if p["request"]["method"] in ("GET", "HEAD", "OPTIONS"):
                    await self._send("Fetch.continueRequest", {"requestId": p["requestId"]})
                else:
                    self.blocked.append(p["request"]["method"] + " " + p["request"]["url"])
                    await self._send("Fetch.failRequest", {"requestId": p["requestId"], "errorReason": "BlockedByClient"})
            elif m.get("id") in self.waiting:
                self.waiting.pop(m["id"]).set_result(m)

    async def call(self, method, **params):
        fut = asyncio.get_running_loop().create_future()
        self.waiting[await self._send(method, params)] = fut
        m = await asyncio.wait_for(fut, 60)
        if "error" in m:
            raise RuntimeError(m["error"])
        return m["result"]

    async def js(self, code):
        r = await self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        return r.get("result", {}).get("value")

    async def go(self, url, wait=2.5):
        await self.call("Page.navigate", url=url)
        await asyncio.sleep(wait)

    async def size(self, w, h):
        await self.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1.5, mobile=False)

    async def shot(self, name, clip=None):
        if ONLY and name not in ONLY:
            return
        params = {"format": "png"}
        if clip:
            params["clip"] = {**clip, "scale": 1}
        r = await self.call("Page.captureScreenshot", **params)
        (SHOTS / f"{name}.png").write_bytes(base64.b64decode(r["data"]))
        print("shot", name)


def admin_token():
    load_dotenv(ROOT / ".env")
    body = json.dumps({"username": "owner", "password": os.environ["SEED_PASSWORD"]}).encode()
    req = urllib.request.Request(API + "/api/auth/login", body, {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))["token"]


# 스크롤해서 특정 제목이 위에 오게 한다(조회만).
def scroll_to(text, offset=90):
    return ("(()=>{const e=[...document.querySelectorAll('h2,h3,h4,b,.alert')].find(x=>x.textContent.includes("
            + json.dumps(text) + "));if(!e)return 'none';window.scrollBy(0,e.getBoundingClientRect().top-%d);return 'ok'})()" % offset)


async def shots():
    SHOTS.mkdir(exist_ok=True)
    async with Browser() as b:
        await b.call("Fetch.enable", patterns=[{"urlPattern": "*"}])
        # 고객 창
        await b.size(760, 900)
        await b.go(FRONT + "/")
        await b.js("localStorage.clear()")
        await b.go(FRONT + "/")
        await b.shot("고객_로그인")
        for cid, code, name, label in [(1, "C-101", "김도윤", "SC01"), (4, "C-104", "최하린", "SC04"), (5, "C-105", "정민서", "SC05"),
                                       (2, "C-102", "이수아", "SC02"), (3, "C-103", "박준호", "SC03")]:
            await b.js("localStorage.setItem('customer_session', %s)" % json.dumps(
                json.dumps({"id": cid, "customer_code": code, "name": name}, ensure_ascii=False)))
            await b.go(FRONT + "/", 4)
            await b.shot("고객_" + label)
        # 관리자 창 (토큰은 출력하지 않는다)
        token = admin_token()
        await b.size(1440, 900)
        await b.go(FRONT + "/admin")
        await b.js("localStorage.setItem('token', %s);localStorage.removeItem('customer_session')" % json.dumps(token))
        # 셀러 비서 패널은 접는다(대화는 새로고침하면 비어 있어 보여 줄 것이 없고, 본문을 넓게 찍는다).
        await b.js("localStorage.setItem('shopcs_ui', JSON.stringify({asstOff: true, menuOff: true}))")
        pages = [
            ("관리_현황", "/dashboard", None),
            ("관리_문의_SC02", "/inquiries?id=6", None),
            ("관리_문의_SC03", "/inquiries?id=2", None),
            ("관리_문의_SC04", "/inquiries?id=3", None),
            ("관리_문의_SC05", "/inquiries?id=5", None),
            ("관리_승인_AP01", "/approvals?id=4", None),
            ("관리_승인_AP06_재입고", "/approvals?id=3", None),
            ("관리_승인_가드차단", "/approvals?id=2", None),
            ("관리_승인_견적대기", "/approvals?id=1", None),
            ("관리_승인_비서요청", "/approvals?id=5", None),
            ("관리_주문_SC04", "/orders/ORD-20261209-0044", None),
            ("관리_주문_지연", "/orders/ORD-20261204-0052", None),
            ("관리_당일출고", "/shipping-today", None),
            ("관리_반품검수", "/returns", None),
            ("관리_상품_SC05", "/products?id=6", None),
            ("관리_승인_AP03", "/approvals?id=6", None),
        ]
        for name, path, _ in pages:
            await b.go(FRONT + "/admin" + path, 3)
            await b.shot(name)
        # 아래쪽이 필요한 화면
        for name, path, head in [("관리_승인_AP01_실행", "/approvals?id=4", "실행"),
                                 ("관리_승인_비서요청_하단", "/approvals?id=5", "승인하면")]:
            await b.go(FRONT + "/admin" + path, 3)
            print(name, await b.js(scroll_to(head)))
            await asyncio.sleep(0.5)
            await b.shot(name)
        # 문의 상세의 다른 탭(탭 전환은 화면 안에서만 일어난다)
        for name, path, tab in [("관리_문의_SC04_대화", "/inquiries?id=3", "고객 대화"),
                                ("관리_문의_SC03_대화", "/inquiries?id=2", "고객 대화"),
                                ("관리_문의_SC01_대화", "/inquiries?id=7", "고객 대화")]:
            await b.go(FRONT + "/admin" + path, 3)
            await b.js("[...document.querySelectorAll('button,a,div,span')].find(e=>e.textContent.trim().startsWith(%s)&&e.textContent.length<20)?.click()" % json.dumps(tab))
            await asyncio.sleep(1.5)
            await b.shot(name)
        await b.js("localStorage.clear()")
        print("blocked non-GET requests:", b.blocked)


async def pdf():
    async with Browser() as b:
        await b.go(HTML.as_uri(), 4)
        r = await b.call("Page.printToPDF", printBackground=True, preferCSSPageSize=True)
        PDF.write_bytes(base64.b64decode(r["data"]))
        print("pdf", PDF.name, PDF.stat().st_size)


if __name__ == "__main__":
    asyncio.run(shots() if sys.argv[1] == "shots" else pdf())
