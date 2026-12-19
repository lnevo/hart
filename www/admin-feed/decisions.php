<?php
// The signed read-only feed of GM page answers, polled by the Mac. Public, but 404 without a good signature:
// GET ?since=<seq>&t=<unix>&sig=<hmac-sha256 of "feed\n<since>\n<t>">, 5-minute window, its own secret.
// POST: the Mac's chat picks for the answer history, signed with the same secret (see below).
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
if ($method === 'POST') {
    // a pick the owner gave in chat (make answer), for the GM page's answer history: body {id, pick, option, question,
    // note, answered}, headers X-Hart-Time and X-Hart-Sig (HMAC of "post\n<time>\n<body>"); 404 without a good signature
    $body = file_get_contents('php://input', false, null, 0, 16385);
    $t = trim((string) ($_SERVER['HTTP_X_HART_TIME'] ?? ''));
    $sig = trim((string) ($_SERVER['HTTP_X_HART_SIG'] ?? ''));
    if ($body === false || strlen($body) > 16384 || !post_signature_ok(feed_secret($dir), $t, $body, $sig, time())) {
        not_found();
    }
    $data = json_decode($body, true);
    $text = fn($key, $max) => is_array($data) && is_string($data[$key] ?? null) ? clean($data[$key], $max) : '';
    $id = $text('id', 20);
    $pick = strtoupper($text('pick', 2));
    if (!preg_match(DECISION_ID, $id) || strlen($pick) !== 1 || strpos(LETTERS, $pick) === false) {
        reply(400, ['ok' => false, 'error' => 'id or pick is not valid']);
    }
    $rec = append_line($dir . '/answers.jsonl', [
        'type' => 'answer', 'id' => $id, 'pick' => $pick, 'note' => $text('note', 1000), 'question' => $text('question', 1000),
        'option' => $text('option', 1000), 'where' => 'chat', 'answered' => $text('answered', 40), 'at' => gmdate('Y-m-d\TH:i:s\Z'),
    ]);
    reply(200, ['ok' => true, 'id' => $id, 'seq' => $rec['seq']]);
}
if ($method !== 'GET' && $method !== 'HEAD') {
    header('Allow: GET, HEAD, POST');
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
