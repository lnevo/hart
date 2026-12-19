<?php
// Shared by admin/api/decisions.php (signed-in answers) and admin-feed/decisions.php (the signed read-only feed).
// Both read and write one private folder beside public_html; nothing here is served on its own.
declare(strict_types=1);

const DECISION_ID = '/^D\d{4}-[0-9a-f]{4}$/';
const FEED_WINDOW_S = 300;
const HISTORY_S = 3 * 86400;
const LETTERS = 'ABCDEF';

if (isset($_SERVER['SCRIPT_FILENAME']) && realpath($_SERVER['SCRIPT_FILENAME']) === __FILE__) {
    http_response_code(404);
    exit;
}

function reply(int $code, array $body): never
{
    http_response_code($code);
    header('Content-Type: application/json');
    header('Cache-Control: no-store');
    echo json_encode($body, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    exit;
}

function fail(int $code, string $error): never
{
    reply($code, ['ok' => false, 'error' => $error]);
}

// The one place that finds the private folder: public_html's parent, then private/decisions (made 0700 if missing).
// $scriptDir is the calling script's own folder and $up the steps from it to public_html's parent
// (3 from admin/api/, 2 from admin-feed/). HART_DECISIONS_DATA replaces it in tests.
function data_dir(string $scriptDir, int $up): string
{
    $dir = getenv('HART_DECISIONS_DATA') ?: dirname($scriptDir, $up) . '/private/decisions';
    if (!is_dir($dir) && !mkdir($dir, 0700, true)) {
        fail(500, 'no data folder');
    }
    return $dir;
}

// config.php in that folder returns ['feed_secret' => hex]
function feed_secret(string $dir): string
{
    $file = $dir . '/config.php';
    $cfg = is_file($file) ? require $file : [];
    $secret = is_array($cfg) ? ($cfg['feed_secret'] ?? '') : '';
    return is_string($secret) ? $secret : '';
}

// One line of text: control characters become spaces, cut to $max characters.
function clean(string $text, int $max): string
{
    $text = trim((string) preg_replace('/[\x00-\x1f\x7f]+/u', ' ', $text));
    return mb_substr($text, 0, $max);
}

// The decisions waiting on the owner, by id: the status portal's summary.json, beside this site's files.
function waiting_items(): array
{
    $file = getenv('HART_DECISIONS_WAITING') ?: dirname(__DIR__, 2) . '/status/data/summary.json';
    $data = is_file($file) ? json_decode((string) file_get_contents($file), true) : null;
    $out = [];
    foreach (is_array($data['decisions'] ?? null) ? $data['decisions'] : [] as $item) {
        if (is_array($item) && is_string($item['id'] ?? null) && is_array($item['options'] ?? null)) {
            $out[$item['id']] = $item;
        }
    }
    return $out;
}

function waiting_options(): array
{
    return array_map(fn($item) => count($item['options']), waiting_items());
}

// A chat answer posted by the Mac: the HMAC covers the word "post", the time as sent and the body as sent.
function post_signature(string $secret, string $t, string $body): string
{
    return hash_hmac('sha256', "post\n$t\n$body", $secret);
}

function post_signature_ok(string $secret, string $t, string $body, string $sig, int $now): bool
{
    if ($secret === '' || $sig === '' || !ctype_digit($t) || strlen($t) > 12 || abs($now - (int) $t) > FEED_WINDOW_S) {
        return false;
    }
    return hash_equals(post_signature($secret, $t, $body), strtolower($sig));
}

// The answers of the last HISTORY_S seconds, newest first: the first line with a pick per id, GM tray or chat (the Mac refuses a later pick on an answered decision).
function recent_answers(array $lines, int $now): array
{
    $latest = [];
    foreach ($lines as $r) {
        $at = is_string($r['at'] ?? null) ? strtotime($r['at']) : false;
        if (($r['type'] ?? '') !== 'answer' || !is_string($r['id'] ?? null) || ($r['pick'] ?? '') === '' || $at === false || isset($latest[$r['id']])) {
            continue;
        }
        if ($now - $at > HISTORY_S) {
            $latest[$r['id']] = null;
            continue;
        }
        $latest[$r['id']] = [
            'id' => $r['id'],
            'pick' => (string) $r['pick'],
            'option' => (string) ($r['option'] ?? ''),
            'question' => (string) ($r['question'] ?? ''),
            'note' => (string) ($r['note'] ?? ''),
            'where' => ($r['where'] ?? '') === 'chat' ? 'chat' : 'tray',
            'at' => $r['at'],
        ];
    }
    $out = array_values(array_filter($latest));
    usort($out, fn($a, $b) => strcmp($b['at'], $a['at']));
    return $out;
}

// The HMAC covers the method word, the cursor as sent and the timestamp as sent.
function feed_signature(string $secret, string $since, string $t): string
{
    return hash_hmac('sha256', "feed\n$since\n$t", $secret);
}

function feed_signature_ok(string $secret, string $since, string $t, string $sig, int $now): bool
{
    if ($secret === '' || $sig === '' || !ctype_digit($t) || strlen($t) > 12 || !ctype_digit($since) || strlen($since) > 12) {
        return false;
    }
    if (abs($now - (int) $t) > FEED_WINDOW_S) {
        return false;
    }
    return hash_equals(feed_signature($secret, $since, $t), strtolower($sig));
}

// Every well-formed line of the answers file, in file order.
function read_lines(string $file): array
{
    $out = [];
    $fh = is_file($file) ? fopen($file, 'rb') : false;
    if ($fh === false) {
        return $out;
    }
    flock($fh, LOCK_SH);
    while (($line = fgets($fh)) !== false) {
        $rec = json_decode($line, true);
        if (is_array($rec) && is_int($rec['seq'] ?? null)) {
            $out[] = $rec;
        }
    }
    flock($fh, LOCK_UN);
    fclose($fh);
    return $out;
}

// Add one line with the next seq, under a lock; a later line for the same id is an edit, and the reader takes the latest.
function append_line(string $file, array $rec): array
{
    $fh = fopen($file, 'c+b');
    if ($fh === false || !flock($fh, LOCK_EX)) {
        fail(500, 'could not record the answer');
    }
    $last = 0;
    while (($line = fgets($fh)) !== false) {
        $old = json_decode($line, true);
        if (is_array($old) && is_int($old['seq'] ?? null)) {
            $last = max($last, $old['seq']);
        }
    }
    $rec['seq'] = $last + 1;
    fseek($fh, 0, SEEK_END);
    $ok = fwrite($fh, json_encode($rec, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n") !== false;
    fflush($fh);
    flock($fh, LOCK_UN);
    fclose($fh);
    @chmod($file, 0600);
    if (!$ok) {
        fail(500, 'could not record the answer');
    }
    return $rec;
}
