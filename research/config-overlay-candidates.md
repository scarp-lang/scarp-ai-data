# Explicit configuration overlays for Scarp v0.0.8-alpha.1

One practical source task layers set, remove and default edits over a
typed map without changing the original snapshot. Each edit returns a
status. A missing key is distinct from a stored empty value, and an edit
that failed to remove a key does not create it. The edit variant keeps
removal separate from setting any string, including "none".

The 14 executable cases cover defaults that preserve existing blanks,
deletion followed by restoration, repeated writes, escaped strings,
Unicode keys that differ in composition, and deterministic sorting of
map output. The independent oracle consults a journal of edits and
tombstones, then projects the final visible map.

~~~sh
python research/config_overlay_corpus.py check
python research/config_overlay_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report config-overlay-evidence.json
python research/config_overlay_corpus.py replay --report config-overlay-evidence.json
~~~

Live validation uses the checksum-pinned official Linux interpreter.
It does not imply licensing approval, promotion or native parity.
