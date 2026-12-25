# Immutable telemetry word candidates for Scarp v0.0.8-alpha.1

These original candidates describe a small example format, not a standard or
a security protocol. The carrier is one unsigned 32-bit word. From most to
least significant, fields are: channel (10 bits), quality (2), signed delta
(12), and sequence (8). Signed delta occupies -2048 through 2047 with
two's-complement wire encoding. The physical word never encodes a negative
carrier. All input-domain failures return `None`.

The field-edit exercise preserves all bits outside the delta while replacing
it. Sequence order is a separate operation: with an 8-bit counter,
forward distances below 128 are ahead (except zero); distance 128 does not
admit a unique direction. These tasks do not implement a stream reorder
buffer or impose a presumed source of authority.

Run `python3 tools/check_telemetry_candidates.py --archive PATH --report REPORT.json`
with the checksum-pinned Linux x86-64 release archive. Re-run to a new report
and compare the bytes. Local direct execution is not Docker or hosted CI,
dataset promotion, licensing approval, or cross-platform verification.
