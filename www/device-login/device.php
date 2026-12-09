<?php
// Remembered devices for the password-protected pages: /status/, /remote/admin/ and /sessions/admin/.
//
// nginx keeps the password: only /device-login/ asks for it (HTTP basic auth, the status login, rate-limited there),
// and this script runs after nginx has checked it. The three areas call the check mode through auth_request on
// every request: a valid hart_device cookie passes, anything else is sent to /device-login/ to sign in.
// The cookie is a random token; the server keeps only its SHA-256. Deleting devices.sqlite signs out every device.
declare(strict_types=1);

const COOKIE = 'hart_device';
const LIFETIME_S = 90 * 86400;      // a device unused for 90 days signs out
const RENEW_AFTER_S = 86400;        // each day a device is used, its 90 days start again
const MAX_AGE_S = 365 * 86400;      // and a year after signing in it asks for the password again
const MAX_DEVICES = 50;
const AREAS = ['/status/', '/remote/admin/', '/sessions/admin/'];

function data_dir(): string
{
    $dir = getenv('HART_DEVICE_DATA') ?: dirname(__DIR__, 2) . '/private/device-login';
    if (!is_dir($dir) && !mkdir($dir, 0700, true)) {
        respond(500, 'no data folder');
    }
    return $dir;
}

function db(): PDO
{
    static $pdo = null;
    if ($pdo === null) {
        $pdo = new PDO('sqlite:' . data_dir() . '/devices.sqlite');
        $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
        $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
        $pdo->exec('PRAGMA busy_timeout = 5000');
        $pdo->exec('CREATE TABLE IF NOT EXISTS devices (
            token_hash TEXT PRIMARY KEY, created INTEGER NOT NULL, renewed INTEGER NOT NULL,
            expires INTEGER NOT NULL, agent TEXT NOT NULL DEFAULT "")');
    }
    return $pdo;
}

function respond(int $code, string $text = ''): never
{
    http_response_code($code);
    header('Cache-Control: no-store');
    if ($text !== '') {
        header('Content-Type: text/plain; charset=utf-8');
        echo $text, "\n";
    }
    exit;
}

function send_cookie(string $value, int $max_age): void
{
    header('Set-Cookie: ' . COOKIE . '=' . $value . '; Max-Age=' . $max_age . '; Path=/; Secure; HttpOnly; SameSite=Lax');
}

function cookie_hash(): ?string
{
    $token = $_COOKIE[COOKIE] ?? '';
    return is_string($token) && preg_match('/\A[0-9a-f]{64}\z/', $token) ? hash('sha256', $token) : null;
}

/** The device row for this request's cookie, or null when it has none, an unknown one or an expired one. */
function current_device(): ?array
{
    $hash = cookie_hash();
    if ($hash === null) {
        return null;
    }
    $stmt = db()->prepare('SELECT * FROM devices WHERE token_hash = ? AND expires > ? AND created > ?');
    $stmt->execute([$hash, time(), time() - MAX_AGE_S]);
    return $stmt->fetch() ?: null;
}

function check(): never
{
    $device = current_device();
    if ($device === null) {
        respond(401);
    }
    $now = time();
    if ($now - (int) $device['renewed'] >= RENEW_AFTER_S) {
        db()->prepare('UPDATE devices SET renewed = ?, expires = ? WHERE token_hash = ?')
            ->execute([$now, $now + LIFETIME_S, $device['token_hash']]);
        send_cookie((string) $_COOKIE[COOKIE], LIFETIME_S);
    }
    respond(204);
}

/** Where to go after signing in: the raw next= value, if it is a path in one of the three areas. */
function next_path(): string
{
    $qs = (string) ($_SERVER['QUERY_STRING'] ?? '');
    $next = str_starts_with($qs, 'next=') ? substr($qs, 5) : '';
    if (!preg_match('~\A/[A-Za-z0-9\-._\~/%?=&+:,;@!$\'()*]*\z~', $next) || str_contains($next, '..')) {
        return AREAS[0];
    }
    foreach (AREAS as $area) {
        if (str_starts_with($next, $area)) {
            return $next;
        }
    }
    return AREAS[0];
}

/** True when the browser says another site started this request (no Sec-Fetch headers: an older browser, allowed). */
function cross_site(bool $navigation): bool
{
    $site = (string) ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? '');
    $dest = (string) ($_SERVER['HTTP_SEC_FETCH_DEST'] ?? '');
    return ($site !== '' && !in_array($site, ['same-origin', 'none'], true))
        || ($navigation && $dest !== '' && $dest !== 'document');
}

function sign_in(): never
{
    if (cross_site(true)) {
        respond(403, 'sign in from this site');
    }
    $now = time();
    $pdo = db();
    $pdo->prepare('DELETE FROM devices WHERE expires <= ?')->execute([$now]);
    if (current_device() === null) {
        $token = bin2hex(random_bytes(32));
        $agent = substr((string) ($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 200);
        $pdo->prepare('INSERT INTO devices (token_hash, created, renewed, expires, agent) VALUES (?, ?, ?, ?, ?)')
            ->execute([hash('sha256', $token), $now, $now, $now + LIFETIME_S, $agent]);
        // Past the cap, the devices used longest ago sign out.
        $pdo->exec('DELETE FROM devices WHERE token_hash NOT IN
            (SELECT token_hash FROM devices ORDER BY renewed DESC LIMIT ' . MAX_DEVICES . ')');
        send_cookie($token, LIFETIME_S);
    }
    header('Location: ' . next_path(), true, 303);
    respond(303);
}

function sign_out(): never
{
    $origin = (string) ($_SERVER['HTTP_ORIGIN'] ?? '');
    $host = (string) ($_SERVER['HTTP_HOST'] ?? '');
    if (cross_site(false) || $origin === '' || parse_url($origin, PHP_URL_HOST) !== $host) {
        respond(403, 'sign-out must come from this site');
    }
    $scope = (string) ($_POST['scope'] ?? '');
    if ($scope === 'all') {
        db()->exec('DELETE FROM devices');
    } elseif ($scope === 'this') {
        $hash = cookie_hash();
        if ($hash !== null) {
            db()->prepare('DELETE FROM devices WHERE token_hash = ?')->execute([$hash]);
        }
    } else {
        respond(400, 'scope must be this or all');
    }
    send_cookie('', 0);
    page($scope === 'all' ? 'Every device is signed out.' : 'This device is signed out.');
}

function page(string $note = ''): never
{
    $count = (int) db()->query('SELECT COUNT(*) FROM devices WHERE expires > ' . time())->fetchColumn();
    $remembered = current_device() !== null && $note === '';
    http_response_code(200);
    header('Cache-Control: no-store');
    header('Content-Type: text/html; charset=utf-8');
    $h = static fn(string $s): string => htmlspecialchars($s, ENT_QUOTES);
    echo '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="robots" content="noindex, nofollow"><title>Remembered devices</title>',
        '<style>body{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem}',
        'button{font:inherit;padding:.4rem .8rem;margin:.25rem 0}form{margin:.5rem 0}</style></head><body>',
        '<h1>Remembered devices</h1>';
    if ($note !== '') {
        echo '<p><strong>', $h($note), '</strong> Close the browser too: until then it may still hold the password.</p>';
    }
    echo '<p>', $remembered ? 'This device is remembered.' : 'This device is not remembered.', ' ',
        $count === 1 ? '1 device is' : $h((string) $count) . ' devices are', ' remembered in all.',
        ' A device unused for 90 days signs out.</p>',
        '<form method="post" action="/device-login/signout"><input type="hidden" name="scope" value="this">',
        '<button>Sign out this device</button></form>',
        '<form method="post" action="/device-login/signout"><input type="hidden" name="scope" value="all">',
        '<button>Sign out all devices</button></form>',
        '<p><a href="/status/">Status</a></p></body></html>';
    exit;
}

function main(): never
{
    $mode = $_SERVER['DEVICE_LOGIN_MODE'] ?? '';
    if ($mode === 'check') {
        check();
    }
    // Only the /device-login/ location, behind nginx's password check, sets signin; a client cannot set it.
    if ($mode !== 'signin' || ($_SERVER['REMOTE_USER'] ?? '') === '') {
        respond(403, 'the password check is missing');
    }
    $path = (string) parse_url((string) ($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH);
    $method = (string) ($_SERVER['REQUEST_METHOD'] ?? 'GET');
    if ($path === '/device-login/signout' && $method === 'POST') {
        sign_out();
    }
    if ($path === '/device-login/devices' && $method === 'GET') {
        page();
    }
    if ($path === '/device-login/' && $method === 'GET') {
        sign_in();
    }
    respond(404, 'not found');
}

main();
