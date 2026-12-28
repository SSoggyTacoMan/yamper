"""The owner's ChatGPT plan as the brain: logging in, staying logged in, asking and searching."""

import base64
import hashlib
import http.server
import json
import threading
import urllib.parse

import pytest
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.hashes import SHA256
from yamper import apps, chatgpt, config, errors, providers
from yamper.chatgpt import MAY_CHAT, ChatGPT, RefusedError
from yamper.openrouter import LoginError
from yamper.state import JsonFile

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
STRANGER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def pack(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def number(value):
    return pack(value.to_bytes((value.bit_length() + 7) // 8, "big"))


def signed(claims, key=KEY, alg="RS256"):
    head = pack(json.dumps({"alg": alg, "kid": "one"}).encode())
    text = f"{head}.{pack(json.dumps(claims).encode())}"
    return f"{text}.{pack(key.sign(text.encode(), padding.PKCS1v15(), SHA256()))}"


class OpenAI:
    """What OpenAI's login does, as far as Yamper sees it."""

    def __init__(self):
        self.now, self.calls, self.problem, self.number = 1_800_000_000.0, [], None, 0
        self.claims, self.key, self.scope, self.nonce = {}, KEY, chatgpt.SCOPES, ""

    def __call__(self, url, form=None, token=""):
        self.calls.append((url, form, token))
        if self.problem:
            raise self.problem
        if url.endswith("jwks.json"):
            public = KEY.public_key().public_numbers()
            key = {"kid": "one", "kty": "RSA", "e": number(public.e), "n": number(public.n)}
            return {"keys": [key]}
        if url.endswith("/models"):
            shown = [("gpt-a", "GPT A", "list"), ("x", "X", "hide"), ("gpt-b", "GPT B", "list")]
            names = ("slug", "display_name", "visibility")
            return {"models": [dict(zip(names, m, strict=True)) for m in shown]}
        if url.endswith("/revoke"):
            return {}
        self.number += 1
        claims = {"iss": "https://auth.openai.com", "aud": form["client_id"], "sub": "me"}
        claims |= {"exp": self.now + 3600, "nonce": self.nonce, **self.claims}
        return {
            "access_token": f"access-{self.number}",
            "refresh_token": f"refresh-{self.number}",
            "id_token": signed(claims, self.key),
            "expires_in": 3600,
            "scope": self.scope,
        }


@pytest.fixture
def openai():
    return OpenAI()


@pytest.fixture
def gpt(openai):
    return ChatGPT(openai, lambda: openai.now, lambda: openai.now)


def start(gpt, openai):
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(gpt.start_login()).query))
    openai.nonce = query["nonce"]
    return query


def log_in(gpt, openai, client="oaiapp_1"):
    gpt.finish_login("the-code", start(gpt, openai)["state"], client)


def test_login_follows_the_rules_and_keeps_everything_here(gpt, openai, capsys, tmp_path):
    query = start(gpt, openai)
    assert query["client_id"] == "dynamic_agent_client" and query["agent_name_hint"] == "Yamper"
    assert query["redirect_uri"] == "http://127.0.0.1:1455/auth/callback"
    assert MAY_CHAT in query["scope"] and query["ext_agent_host_id"].startswith("urn:uuid:")
    gpt.finish_login("the-code", query["state"], "oaiapp_1")
    form = next(f for u, f, _ in openai.calls if u.endswith("/token"))
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert pack(digest) == query["code_challenge"] and form["client_id"] == "oaiapp_1"
    assert gpt.connected and gpt.token() == "access-1"
    file = tmp_path / "state" / "chatgpt.json"
    assert file.stat().st_mode & 0o777 == 0o600
    assert ChatGPT(openai, now=lambda: openai.now).token() == "access-1"  # after a restart
    said = capsys.readouterr().out
    assert not any(word in said for word in ("access-", "refresh-", "the-code"))


def test_a_phone_that_reloads_the_page_gets_the_same_login(gpt, openai):
    first = gpt.start_login()
    openai.now += 800
    assert gpt.start_login() == first
    openai.now += 800  # it counts from the last time
    assert gpt.start_login() == first
    openai.now += 901
    assert gpt.start_login() != first


def test_login_refuses_what_does_not_fit(gpt, openai):
    with pytest.raises(LoginError, match="too long"):
        gpt.finish_login("code", "state", "oaiapp_1")
    query = start(gpt, openai)
    with pytest.raises(LoginError, match="earlier try"):
        gpt.finish_login("code", "wrong", "oaiapp_1")
    with pytest.raises(LoginError, match="not complete"):  # the wrong one did not end the login
        gpt.finish_login("code", query["state"], "")
    with pytest.raises(LoginError, match="too long"):
        gpt.finish_login("code", query["state"], "oaiapp_1")
    query = start(gpt, openai)
    openai.now += 901
    with pytest.raises(LoginError, match="too long"):
        gpt.finish_login("code", query["state"], "oaiapp_1")
    assert not gpt.connected and not openai.calls


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://evil.example"},
        {"aud": "oaiapp_2"},
        {"exp": 1_799_990_000},
        {"nonce": "another"},
        {"sub": ""},
    ],
)
def test_an_identity_that_is_not_right_is_refused(gpt, openai, claims):
    openai.claims = claims
    with pytest.raises(LoginError, match="did not accept"):
        log_in(gpt, openai)
    assert not gpt.connected


def test_an_identity_that_someone_else_signed_is_refused(gpt, openai):
    openai.key = STRANGER
    with pytest.raises(LoginError, match="did not accept"):
        log_in(gpt, openai)


def test_without_permission_for_the_plan_it_asks_again(gpt, openai):
    openai.scope = "openid profile email"
    with pytest.raises(LoginError, match="Allow it"):
        log_in(gpt, openai)
    assert not gpt.connected
    query = start(gpt, openai)
    assert query["client_id"] == "oaiapp_1" and query["prompt"] == "consent"
    openai.scope = chatgpt.SCOPES
    gpt.finish_login("code", query["state"])  # OpenAI may leave the number out now
    assert gpt.connected and "prompt" not in start(gpt, openai)


def test_another_account_does_not_take_over(gpt, openai):
    log_in(gpt, openai)
    openai.claims = {"sub": "someone else"}
    with pytest.raises(LoginError, match="Disconnect this one"):
        log_in(gpt, openai)
    assert gpt.token() == "access-1"
    gpt.disconnect()
    with pytest.raises(LoginError, match="Start again"):
        log_in(gpt, openai)
    log_in(gpt, openai, "oaiapp_2")  # now it is a new registration
    assert gpt.connected


def test_the_key_is_renewed_in_time_and_only_once(gpt, openai):
    log_in(gpt, openai)
    openai.now += 3000
    assert gpt.token() == "access-1"
    openai.now += 400
    got = []
    threads = [threading.Thread(target=lambda: got.append(gpt.token())) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(got) == {"access-2"}
    form = openai.calls[-1][1]
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "refresh-1"
    assert "scope" not in form


def test_a_bad_connection_does_not_log_out_but_the_end_does(gpt, openai):
    log_in(gpt, openai)
    openai.now += 3400
    openai.problem = OSError("no")
    assert gpt.token() == "access-1"  # still good for a few minutes
    openai.now += 400
    with pytest.raises(errors.ServiceError) as caught:
        gpt.token()
    assert caught.value.kind == errors.OFFLINE and gpt.connected
    openai.problem = RefusedError(400, "invalid_grant")
    with pytest.raises(errors.ServiceError) as caught:
        gpt.token()
    assert caught.value.kind == errors.AUTH and not gpt.connected


def test_a_clock_that_is_wrong_gets_a_new_key(gpt, openai):
    log_in(gpt, openai)
    openai.now -= 90 * 86400
    assert gpt.token() == "access-2"


def test_an_unused_login_stays_alive(gpt, openai):
    log_in(gpt, openai)
    gpt.refresh()
    openai.now += 8 * 86400
    gpt.refresh()
    assert gpt.token() == "access-2"


def test_models_are_those_that_chatgpt_lists(gpt, openai):
    log_in(gpt, openai)
    assert gpt.model("") == "gpt-a" and gpt.models == [["gpt-a", "GPT A"], ["gpt-b", "GPT B"]]
    assert gpt.model("gpt-b") == "gpt-b" and gpt.model("gone") == "gpt-a"


def test_a_question_waits_for_the_list_that_is_being_read(gpt, openai, monkeypatch):
    log_in(gpt, openai)
    reading, go_on, real = threading.Event(), threading.Event(), gpt._request

    def slow(url, *args, **options):
        reading.set()
        go_on.wait(5)
        return real(url, *args, **options)

    monkeypatch.setattr(gpt, "_request", slow)
    threading.Thread(target=gpt.refresh, daemon=True).start()
    assert reading.wait(5)
    threading.Timer(0.1, go_on.set).start()
    assert gpt.model("") == "gpt-a"


def test_a_quick_question_goes_to_a_light_model(gpt, openai):
    log_in(gpt, openai)
    assert gpt.model("", quick=True) == "gpt-a"  # there is no light one
    gpt.models = [[n, n] for n in ("gpt-9-astra", "gpt-9-lunar", "gpt-9-luna", "gpt-8-luna")]
    assert gpt.model("", quick=True) == "gpt-9-luna" and gpt.model("") == "gpt-9-astra"
    assert gpt.model("gpt-9-astra", quick=True) == "gpt-9-astra"  # the owner chose


def test_disconnecting_tells_openai(gpt, openai, tmp_path):
    log_in(gpt, openai)
    assert gpt.disconnect() is True and not gpt.connected
    url, form, _ = openai.calls[-1]
    assert url.endswith("/oauth/revoke") and form["token"] == "refresh-1"
    log_in(gpt, openai)
    openai.problem = OSError("no")
    assert gpt.disconnect() is False and not gpt.connected
    assert "refresh" not in (tmp_path / "state" / "chatgpt.json").read_text()
    gpt.forget()
    assert not (tmp_path / "state" / "chatgpt.json").exists()


@pytest.mark.parametrize("data", [{"refresh_token": 5}, {"refresh_token": "x"}, {"host": []}])
def test_a_damaged_file_means_logging_in_again(openai, tmp_path, data):
    store = JsonFile(tmp_path / "chatgpt.json")
    store.save(data)
    gpt = ChatGPT(openai, store=store)
    assert not gpt.connected and gpt.start_login()


# --- Asking, with the real client against a small server ---


def event(kind, **data):
    return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"


def text(*pieces):
    return [event("response.output_text.delta", delta=p) for p in pieces]


DONE = event("response.completed", response={"id": "r", "output": []})


class Responses(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, body, self.headers["Authorization"]))
        status, answer = self.server.answers.pop(0)
        data = "".join(answer) if isinstance(answer, list) else json.dumps(answer)
        self.send_response(status)
        kind = "text/event-stream" if isinstance(answer, list) else "application/json"
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(data.encode())


@pytest.fixture
def server(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Responses)
    server.seen, server.answers = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(config, "CHATGPT_URL", f"http://127.0.0.1:{server.server_address[1]}/v1")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def ai(gpt, openai, server):
    log_in(gpt, openai)
    ai = providers.CloudAI(gpt=gpt, sleep=lambda _s: None)
    ai.brain = lambda: "chatgpt"
    return ai


ASKED = [{"role": "system", "content": "You are Yamper."}, {"role": "user", "content": "Hi"}]


def test_a_question_has_only_what_the_plan_allows(ai, server):
    server.answers = [(200, [*text("Hel", "lo."), DONE])]
    assert list(ai.stream(ASKED)) == ["Hel", "lo."]
    path, body, key = server.seen[0]
    assert path == "/v1/responses" and key == "Bearer access-1"
    assert body == {
        "model": "gpt-a",
        "instructions": "You are Yamper.",
        "input": [{"role": "user", "content": "Hi"}],
        "reasoning": {"effort": "low"},
        "store": False,
        "stream": True,
    }


def test_tools_go_out_in_a_group_and_come_back(ai, server):
    item = {"type": "function_call", "id": "f", "call_id": "c1", "name": "todo_read"}
    item |= {"namespace": "yamper", "arguments": '{"filter": "today"}', "status": "completed"}
    server.answers = [(200, [event("response.output_item.done", item=item, output_index=0), DONE])]
    tools = [apps.TOOLS["todo_read"].schema("todo_read")]
    [call] = ai.stream(ASKED, tools)
    assert call == apps.ToolCall("c1", "todo_read", {"filter": "today"})
    [group] = server.seen[0][1]["tools"]
    assert group["type"] == "namespace" and group["tools"][0]["name"] == "todo_read"
    server.answers = [(200, [*text("Milk."), DONE])]
    talk = [*ASKED, apps.assistant_message([call]), apps.tool_message(call, "milk")]
    assert list(ai.stream(talk, tools)) == ["Milk."]
    _, used, answer = server.seen[1][1]["input"]
    assert used["type"] == "function_call" and used["namespace"] == "yamper"
    assert answer == {"type": "function_call_output", "call_id": "c1", "output": "milk"}


def failed(code):
    return event("response.failed", response={"id": "r", "error": {"code": code, "message": "m"}})


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ((429, {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}), errors.PLAN),
        ((200, [failed("subscription_sharing_usage_limit_exceeded")]), errors.PLAN),
        ((403, {"error": {"code": "subscription_sharing_user_not_eligible"}}), errors.NOT_ALLOWED),
        ((403, {"detail": "not in this country"}), errors.NOT_ALLOWED),
        ((503, {"error": {"code": "subscription_sharing_usage_unavailable"}}), errors.UNAVAILABLE),
        ((200, []), errors.UNAVAILABLE),
        ((200, [event("response.incomplete", response={"id": "r"})]), errors.EMPTY),
    ],
)
def test_problems_are_told_apart_and_nothing_else_is_tried(ai, server, monkeypatch, answer, kind):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-this-costs-money")
    server.answers = [answer, answer]
    with pytest.raises(errors.ServiceError) as caught:
        list(ai.stream(ASKED))
    assert caught.value.kind == kind and ai.plan_full == (kind == errors.PLAN)
    assert not ai.refused and all(key == "Bearer access-1" for _, _, key in server.seen)
    ai.unblock()
    server.answers = [(200, [*text("Back."), DONE])]
    assert list(ai.stream(ASKED)) == ["Back."] and not ai.plan_full


def test_a_refused_key_is_renewed_once(ai, server):
    no = (401, {"error": {"code": "subscription_sharing_invalid_user"}})
    server.answers = [no, (200, [*text("Hi."), DONE])]
    assert list(ai.stream(ASKED)) == ["Hi."]
    assert [key for _, _, key in server.seen] == ["Bearer access-1", "Bearer access-2"]
    server.answers = [no, no]
    with pytest.raises(errors.ServiceError) as caught:
        list(ai.stream(ASKED))
    assert caught.value.kind == errors.AUTH and ai.refused


def test_a_model_that_cannot_think_less_is_asked_without(ai, server):
    no = {"error": {"code": "subscription_sharing_unsupported_capability", "param": "reasoning"}}
    server.answers = [(400, no), (200, [*text("Hi."), DONE]), (200, [*text("Hi."), DONE])]
    assert list(ai.stream(ASKED)) == ["Hi."] and list(ai.stream(ASKED)) == ["Hi."]
    assert ["reasoning" in body for _, body, _ in server.seen] == [True, False, False]


def test_a_hard_question_gets_more_thinking_from_the_same_model(ai, server, monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-this-costs-money")
    server.answers = [(200, [*text("Hi."), DONE])]
    assert ai.can_think() and list(ai.stream(ASKED, deep=True)) == ["Hi."]
    body = server.seen[0][1]
    assert body["model"] == "gpt-a" and body["reasoning"] == {"effort": "medium"}


def test_only_a_quick_question_goes_to_the_light_model(ai, gpt, server):
    gpt.model("")
    gpt.models = [["gpt-9-astra", "Astra"], ["gpt-9-luna", "Luna"]]
    server.answers = [(200, [*text("Hi."), DONE]) for _ in range(3)]
    list(ai.stream(ASKED))
    list(ai.stream(ASKED, deep=True))
    ai.search("Weather?", "Be short.")
    used = [body["model"] for _, body, _ in server.seen]
    assert used == ["gpt-9-luna", "gpt-9-astra", "gpt-9-astra"]


def test_searching_is_part_of_the_plan(ai, server):
    note = {"type": "url_citation", "url": "https://example.com/a", "title": "A"}
    note |= {"start_index": 0, "end_index": 1}
    bad = {**note, "url": "javascript:alert(1)"}
    part = {"type": "output_text", "text": "Sunny.", "annotations": [note, bad, note]}
    item = {"type": "message", "id": "m", "role": "assistant", "status": "completed"}
    item["content"] = [part]
    done = event("response.output_item.done", item=item, output_index=1)
    server.answers = [(200, [*text("Sun", "ny."), done, DONE])]
    assert ai.can_search()
    assert ai.search("Weather?", "Be short.") == ("Sunny.", [["A", "https://example.com/a"]])
    assert server.seen[0][1]["tools"] == [{"type": "web_search", "search_context_size": "low"}]


def test_a_login_that_ended_says_so(ai, gpt):
    gpt.disconnect()
    assert not ai.has_chat_key() and not ai.can_search()
    with pytest.raises(errors.ServiceError) as caught:
        list(ai.stream(ASKED))
    assert caught.value.kind == errors.AUTH


def test_the_real_request_reads_only_the_code_of_a_no(server, monkeypatch):
    server.answers = [(400, {"error": "invalid_grant", "error_description": "secret words"})]
    monkeypatch.setattr(config, "LLM_TIMEOUT", 5.0)

    def read(handler):
        handler.rfile.read(int(handler.headers["Content-Length"]))
        data = json.dumps(server.answers.pop(0)[1]).encode()
        handler.send_response(400)
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    monkeypatch.setattr(Responses, "do_POST", read)
    with pytest.raises(RefusedError) as caught:
        chatgpt._request(config.CHATGPT_URL, {"a": "b"})
    assert caught.value.code == "invalid_grant" and "secret" not in str(caught.value)
