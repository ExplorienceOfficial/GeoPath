"""
GeoPath Engine — Ortak HTTP İstemcisi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Bütün dış veri istekleri buradan geçer:
  • TLS sertifikaları doğrulanır (AFAD istisnası için bkz. `verify`)
  • Geçici hatalarda (zaman aşımı, 429, 5xx) artan bekleme ile yeniden dener
"""
import json
import ssl
import time
import urllib.error
import urllib.request

USER_AGENT = "GeoPath-PRO/3.1"
_VERIFIED = ssl.create_default_context()
_RETRYABLE = {429, 500, 502, 503, 504}


def _unverified():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def get_bytes(url, data=None, headers=None, timeout=20, retries=2, verify=True):
    """
    URL'yi indirir. `data` verilirse POST yapılır.
    `verify=False` yalnızca kök sertifikası Windows/Python deposunda bulunmayan,
    gizli bilgi göndermediğimiz kamu servisleri (AFAD) içindir.
    """
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    ctx = _VERIFIED if verify else _unverified()
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in _RETRYABLE:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
        if attempt < retries:
            time.sleep(0.8 * (2 ** attempt))
    raise last


def get_json(url, **kw):
    return json.loads(get_bytes(url, **kw).decode("utf-8-sig"))
