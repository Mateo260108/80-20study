import os
import threading
import time
import urllib.request
import webbrowser

from dotenv import load_dotenv

load_dotenv()

import uvicorn


def open_when_ready(url: str) -> None:
    for _ in range(100):
        try:
            urllib.request.urlopen(f"{url}/api/subjects", timeout=1)
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(0.2)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    url = f"http://127.0.0.1:{port}"
    print(f"80/20 Study -> {url}")
    if os.getenv("OPEN_BROWSER", "1") != "0":
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run("app.server:app", host="127.0.0.1", port=port)
