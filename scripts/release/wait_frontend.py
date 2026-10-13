"""Bounded CI readiness polling; never enables an API or model provider."""
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen


def wait_frontend(timeout=60):
    deadline=monotonic()+timeout
    while monotonic()<deadline:
        try:
            with urlopen('http://127.0.0.1:5173/',timeout=min(3,max(.1,deadline-monotonic()))) as response:
                if response.status==200:
                    print('Frontend ready');return
        except (URLError,TimeoutError,OSError):
            pass
        sleep(min(.5,max(0,deadline-monotonic())))
    raise SystemExit('Frontend did not become ready within '+str(timeout)+' seconds. See vite.log artifact.')


if __name__=='__main__':wait_frontend()
