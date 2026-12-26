"""Stop hook stub: does nothing and exits 0."""

# why: a session started before the hook was removed still runs it, and a missing file blocks its every stop; a later lane deletes this
