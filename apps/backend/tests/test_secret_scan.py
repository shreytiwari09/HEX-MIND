"""The deterministic secret scan of a milestone's diff: what blocks, what must not, and which files
it sees. Every secret here is made up."""

from pathlib import Path

import pytest

from app.context.redact import find_secrets
from app.missions.validators import added_lines, changed_files, scan_secrets
from app.workspace import git

VALUE = "a1b2c3d4e5f6a7b8"
PEM_BODY = "MIIEpAIBAAKCAQEA7bq0notarealkeynotarealkey"
HARD_CODED = ["a hard-coded secret value"]


def diff_of(path: str, *lines: str) -> str:
    added = "".join(f"+{line}\n" for line in lines)
    return f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{added}"


def found(path: str, *lines: str) -> list[tuple[str | None, int | None]]:
    return [(f.file, f.line) for f in scan_secrets(diff_of(path, *lines))]


@pytest.mark.parametrize(
    "line",
    [
        # a default for a missing environment variable
        'SECRET_KEY = os.environ.get("SECRET_KEY", "super-secret-key-123")',
        'SECRET_KEY = os.getenv("SECRET_KEY") or "super-secret-key-123"',
        "const JWT_SECRET = process.env.JWT_SECRET || 'my-jwt-secret-key'",
        "  secret: process.env.SESSION_SECRET ?? 'keyboard-cat-secret',",
        "  password: process.env.DB_PASS || 'Winter2024!',",
        "$secret = getenv('APP_SECRET') ?: 'Zx9Kd83hdLq0';",
        "SECRET = ENV.fetch('SECRET_KEY', 'Zx9Kd83hdLq0')",
        # inside a string or a comment
        f'URL = "https://api.example.com/v1/data?api_key={VALUE}"',
        f"fetch(`https://api.example.com/data?access_token={VALUE}&q=${{q}}`)",
        'conn = connect("SERVER=db;UID=sa;Password=Sup3rS3cret!;")',
        'dsn := "host=db user=app password=Sup3rS3cret! dbname=app"',
        f'run(["curl", "-H", "X-API-Key: {VALUE}"])',
        f"# API_KEY={VALUE}",
        f"  // token: {VALUE}",
        f"<!-- api_key={VALUE} -->",
        # typed, converted or declared with :=
        f"const token: Maybe<string> = '{VALUE}'",
        f'val apiKey: String? = "{VALUE}"',
        f"const apiKey = <string>'{VALUE}'",
        f"const token = String('{VALUE}')",
        f'apiKey := "{VALUE}"',
        # looks like a test value, but is as long as a real one
        f'API_KEY = "test-{VALUE}"',
        # letters only, but no word
        'api_key = "hGtRqWbNmLpZxCvKjDsF"',
    ],
)
def test_a_literal_secret_in_source_code_is_found(line: str) -> None:
    assert find_secrets(line, code=True) == HARD_CODED


@pytest.mark.parametrize(
    "line",
    [
        f"API_KEY={VALUE}",
        "password: Sup3rS3cret!",
        "password: a&Kd83hd!x",
        "PASSWORD=$ecret123!x",
        "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-Sup3rS3cret}",
        f'curl -H "X-API-Key: {VALUE}" https://x',
    ],
)
def test_a_secret_in_a_text_file_is_found(line: str) -> None:
    assert find_secrets(line) == HARD_CODED


@pytest.mark.parametrize(
    ("path", "line"),
    [
        # apps that need no key at all
        ("index.html", "      const tokens = tokenize(expression);"),
        ("index.html", "      <label>Password:</label>"),
        ("tests/test_hangman.py", 'game = Hangman(secret_word="python")'),
        ("src/lexer.js", "const TOKEN_NUMBER = 'NUMBER'"),
        ("src/lexer.ts", "export type TokenType = 'number' | 'operator'"),
        ("src/theme.ts", "  tokenColor: '#ffffff',"),
        # names, types and messages
        ("auth.py", 'return Token(access_token=token, token_type="bearer")'),
        ("auth.py", 'scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")'),
        ("auth.js", "errors.password = 'Required'"),
        ("auth.js", "const TOKEN_KEY = 'authToken'"),
        ("auth.js", "const TOKEN_KEY = 'todo_app_token'"),
        ("auth.js", "const type = process.env.TOKEN_TYPE || 'bearer'"),
        ("auth.py", "CSRF_TOKEN_HEADER = 'X-CSRF-Token'"),
        ("README.md", "const getToken = (userId: string) => sign(userId)"),
        ("README.md", "  token: `Basic ${encode(user)}`"),
        # the fix the message asks for
        ("docker-compose.yml", "  POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}"),
        ("docker-compose.yml", "  POSTGRES_PASSWORD_FILE: /run/secrets/db_password"),
        ("ci.yml", "  GITHUB_TOKEN: ${{secrets.GITHUB_TOKEN}}"),
        ("main.tf", "password = var.db_password"),
        ("README.md", "const apiKey = process.env.API_KEY_2"),
        ("README.md", 'api_key = os.environ["API_KEY"]'),
        ("run.sh", "TOKEN=$(cat /run/token)"),
        ("app.js", "fetch(`/data?api_key=${apiKey}&page=${page}`)"),
        ("app.py", 'url = f"/data?token={token}"'),
        # placeholders, numbers and version pins
        ("README.md", "export OPENAI_API_KEY=your-api-key-here"),
        ("README.md", "OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx"),
        ("README.md", "API_KEY=<your key>"),
        ("test_auth.py", 'user = make_user(password="password123")'),
        ("config.yaml", "max_tokens: 128000"),
        ("requirements.txt", "tiktoken==0.8.0"),
        ("poetry.lock", 'tokenizers = ">=0.14,<0.15"'),
        ("yarn.lock", '    jsonwebtoken: "npm:^9.0.2"'),
        # code that handles keys without holding one
        ("pem.js", "s.replace('-----BEGIN PRIVATE KEY-----', '').replace('-----END', '')"),
    ],
)
def test_a_harmless_line_does_not_block(path: str, line: str) -> None:
    assert found(path, line) == []


def test_a_private_key_is_found_over_several_lines_and_in_one_string() -> None:
    begin, end = "-----BEGIN RSA PRIVATE KEY-----", "-----END RSA PRIVATE KEY-----"
    assert found("src/key.js", "// signing", f"const k = `{begin}", PEM_BODY, f"{end}`") == [
        ("src/key.js", 2)
    ]
    assert found("config.yaml", "key: |", f"  {begin}", f"  {PEM_BODY}", f"  {end}") == [
        ("config.yaml", 2)
    ]
    assert found("a.json", f'"private_key": "{begin}\\n{PEM_BODY}\\n{end}\\n"') == [("a.json", 1)]
    encrypted = (begin, "Proc-Type: 4,ENCRYPTED", "DEK-Info: AES-128-CBC,00", "", PEM_BODY, end)
    assert found("notes.txt", *encrypted) == [("notes.txt", 1)]


@pytest.mark.parametrize(
    ("path", "line"),
    [
        ("config.json", f'  "api_key": "{VALUE}",'),
        ("app.py", f"app.config['SECRET_KEY'] = '{VALUE}'"),
        ("app.py", f'settings = {{"password": "{VALUE}"}}'),
    ],
)
def test_a_secret_behind_a_quoted_name_is_found(path: str, line: str) -> None:
    assert found(path, line) == [(path, 1)]


@pytest.mark.parametrize(
    "line",
    [
        '    "jsonwebtoken": "^9.0.2",',
        '    "js-tokens": "^3.0.0 || ^4.0.0"',
        '    "node_modules/js-tokens": {',
        '      "resolved": "https://registry.npmjs.org/js-tokens/-/js-tokens-4.0.0.tgz",',
        '  "tokenType": "bearer",',
    ],
)
def test_ordinary_json_does_not_block(line: str) -> None:
    assert found("package-lock.json", line) == []


def test_an_example_settings_file_may_exist_but_not_hold_a_secret() -> None:
    assert found(".env.example", "API_KEY=your-api-key-here", "PORT=3000") == []
    assert found("api/.env.sample", "API_KEY=") == []
    assert found(".env.example", f"API_KEY={VALUE}") == [(".env.example", 1)]
    assert found(".env", "PORT=3000") == [(".env", None)]


def test_html_scripts_are_read_as_code() -> None:
    line = f"  const apiKey = '{VALUE}'"
    assert found("index.html", line) == [("index.html", 1)]
    assert found("old.HTM", "  const password = generate2(length);") == []


def test_every_added_file_is_named_as_it_is_on_disk(tmp_path: Path) -> None:
    git.init_repo(tmp_path)
    (tmp_path / "old.p12").write_bytes(b"\0\1")
    (tmp_path / "old.pem").write_text("x\n")
    git.commit_all(tmp_path, "before")
    (tmp_path / "old.p12").unlink()
    (tmp_path / "old.pem").unlink()
    names = {"café/server.pem", "my keys/a b.js", "my keys/server.p12", 'my keys/q"é.key'}
    for name in names:
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True)
        # p12 is binary, so git prints no `+++` line for it
        file.write_bytes(b"\0\1" if name.endswith("p12") else b"const key = process.env.API_KEY\n")
    diff = git.commit_diff(tmp_path, git.commit_all(tmp_path, "after"))

    assert set(changed_files(diff)) == names  # and not the deleted files
    assert {f.file for f in scan_secrets(diff)} == names - {"my keys/a b.js"}
    assert {path for path, _, _ in added_lines(diff)} == names - {"my keys/server.p12"}


def test_an_added_line_that_looks_like_a_file_header_is_still_a_line() -> None:
    assert added_lines(diff_of("a.js", "++ i", "x = 1")) == [
        ("a.js", 1, "++ i"),
        ("a.js", 2, "x = 1"),
    ]


def test_a_form_feed_does_not_hide_the_rest_of_the_line() -> None:
    assert found("a.py", f'\fapi_key = "{VALUE}"', "x = 1") == [("a.py", 1)]
