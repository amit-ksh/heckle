# TranscriptTurn

One turn of a call: mono timestamp, speaker, text, and an optional note.

## Props
`speaker` (`agent` or `heckler`; hecklers get a lime square before the name), `name`, `time` (mm:ss), children (text, with Highlights on cited words), `flagged` (a `fail-soft` row: this turn holds a contradicted claim), `note` + `noteKind` (`truth` for a caller truth change in mono; default is a fail-coloured finding note).

## Rules
- Stack turns inside a paper-raised container; hairlines separate them.
- Never paraphrase: transcripts are evidence.
