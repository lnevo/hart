<?php
// The signed read-only feed of GM page answers, polled by the Mac. Public, but 404 without a good signature:
// GET ?since=<seq>&t=<unix>&sig=<hmac-sha256 of "feed\n<since>\n<t>">, 5-minute window, its own secret.
declare(strict_types=1);

require dirname(__DIR__) . '/admin/api/decisions_lib.php';

function not_found(): never
{
    http_response_code(404);
    header('Cache-Control: no-store');
    exit;
}

$dir = data_dir(__DIR__, 2);
$method = $_SERVER['REQUEST_METHOD'] ?? '';
if ($method !== 'GET' && $method !== 'HEAD') {
    header('Allow: GET, HEAD');
    http_response_code(405);
    exit;
}
$since = (string) ($_GET['since'] ?? '0');
$t = (string) ($_GET['t'] ?? '');
$sig = (string) ($_GET['sig'] ?? '');
if (!feed_signature_ok(feed_secret($dir), $since, $t, $sig, time())) {
    not_found();
}
$all = read_lines($dir . '/answers.jsonl');
// the Mac does not need who answered a decision: leave the user out. A ticket keeps it, as the desk reads who sent it.
$lines = array_values(array_map(
    fn($r) => ($r['type'] ?? '') === 'ticket' ? $r : array_diff_key($r, ['user' => 1]),
    array_filter($all, fn($r) => $r['seq'] > (int) $since)
));
$top = $all ? max(array_column($all, 'seq')) : 0;
http_response_code(200);
header('Content-Type: application/json');
header('Cache-Control: no-store');
if ($method === 'GET') {
    echo json_encode(['ok' => true, 'max_seq' => $top, 'lines' => $lines], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}
