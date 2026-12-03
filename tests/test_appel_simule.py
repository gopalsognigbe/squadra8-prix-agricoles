"""Tests du faux appelant terminal (httpx.MockTransport)."""

from __future__ import annotations

import io
from contextlib import redirect_stdout

import httpx
from twilio.request_validator import RequestValidator

from scripts import appel_simule as A

JETON = "jeton-appel-simule-abcdef012345"


def test_calculer_signature_valide():
    params = A.construire_params("CA" + "1" * 32)
    url = "https://exemple.test/twilio/voice"
    sig = A.calculer_signature(JETON, url, params)
    assert RequestValidator(JETON).validate(url, params, sig)


def test_boucle_play_gather_hangup(monkeypatch):
    etat = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        etat["n"] += 1
        assert "X-Twilio-Signature" in request.headers
        assert JETON not in request.content.decode()
        if request.url.path.endswith("/voice"):
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<Response>"
                '<Gather action="/twilio/gather" numDigits="1" timeout="6">'
                "<Play>/audio/A10.wav</Play>"
                "</Gather>"
                "</Response>"
            )
            return httpx.Response(200, text=xml)
        # gather
        body = request.content.decode()
        assert "Digits=1" in body
        xml = '<?xml version="1.0" encoding="UTF-8"?>' "<Response><Hangup /></Response>"
        return httpx.Response(200, text=xml)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="http://localhost:8000")
    monkeypatch.setattr(A, "_jouer_audio", lambda *a, **k: None)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = A.boucle(
            base="http://localhost:8000",
            url_signee="http://localhost:8000",
            jeton=JETON,
            max_tours=5,
            muet=True,
            verbose=False,
            auto=["1"],
            client=client,
        )
    assert code == 0
    out = buf.getvalue()
    assert JETON not in out
    assert "Hangup" in out or "terminé" in out.casefold()


def test_silence_sans_digits(monkeypatch):
    vus = []

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.query
        if isinstance(q, bytes):
            q = q.decode()
        vus.append(request.url.path + ("?" + q if q else ""))
        if request.url.path.endswith("/voice"):
            return httpx.Response(
                200,
                text='<?xml version="1.0"?><Response>'
                '<Gather action="/twilio/gather" numDigits="1"><Say>x</Say></Gather>'
                "</Response>",
            )
        body = request.content.decode()
        assert "Digits=" not in body
        return httpx.Response(
            200, text='<?xml version="1.0"?><Response><Hangup/></Response>'
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://localhost:8000"
    )
    monkeypatch.setattr(A, "_dire_say", lambda *a, **k: None)
    code = A.boucle(
        base="http://localhost:8000",
        url_signee="http://localhost:8000",
        jeton=JETON,
        max_tours=3,
        muet=True,
        verbose=False,
        auto=[""],  # silence
        client=client,
    )
    assert code == 0
    assert any("silence=1" in u for u in vus)


def test_redirect_suivi(monkeypatch):
    chemins = []

    def handler(request: httpx.Request) -> httpx.Response:
        chemins.append(request.url.path)
        if request.url.path.endswith("/voice"):
            return httpx.Response(
                200,
                text='<?xml version="1.0"?><Response>'
                '<Redirect method="POST">/twilio/gather?silence=1</Redirect>'
                "</Response>",
            )
        return httpx.Response(
            200, text='<?xml version="1.0"?><Response><Hangup/></Response>'
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://localhost:8000"
    )
    code = A.boucle(
        base="http://localhost:8000",
        url_signee="http://localhost:8000",
        jeton=JETON,
        max_tours=5,
        muet=True,
        verbose=False,
        auto=None,
        client=client,
    )
    assert code == 0
    assert "/twilio/gather" in chemins


def test_max_tours(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text='<?xml version="1.0"?><Response>'
            '<Gather action="/twilio/gather" numDigits="1"><Say>x</Say></Gather>'
            "</Response>",
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://localhost:8000"
    )
    monkeypatch.setattr(A, "_dire_say", lambda *a, **k: None)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = A.boucle(
            base="http://localhost:8000",
            url_signee="http://localhost:8000",
            jeton=JETON,
            max_tours=2,
            muet=True,
            verbose=False,
            auto=["1", "1", "1"],
            client=client,
        )
    assert code == 0
    assert "max-tours" in buf.getvalue().casefold()


def test_403_message_clair(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="no")

    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://localhost:8000"
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = A.boucle(
            base="http://localhost:8000",
            url_signee="http://localhost:8000",
            jeton=JETON,
            max_tours=1,
            muet=True,
            verbose=False,
            auto=None,
            client=client,
        )
    assert code == 2
    assert "403" in buf.getvalue()
    assert JETON not in buf.getvalue()


def test_play_relatif_et_afplay_absent(monkeypatch):
    appels = []

    def faux_play(url, *, muet):
        appels.append((url, muet))

    monkeypatch.setattr(A, "_jouer_audio", faux_play)
    xml = '<?xml version="1.0"?><Response><Play>/audio/X.wav</Play><Hangup/></Response>'
    action, digits, hangup = A.executer_twiml(
        xml, base="http://localhost:8000", muet=True, auto=None, auto_i=[0]
    )
    assert hangup is True
    assert appels == [("http://localhost:8000/audio/X.wav", True)]
