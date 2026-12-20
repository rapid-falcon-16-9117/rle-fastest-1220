"""Fastest run-length encoder.

Reads the only file in /input (<id>.in, one line of lowercase letters)
and writes its run-length encoding to /output/<id>.out, e.g. the line
aaabbc becomes a3b2c1.  MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR override
the two directories when set (used for local testing).

Method: no per-letter and no per-run Python loop.  The input is treated
as one little-endian big integer, so byte i of the integer is letter i
and whole-string operations run in C over all positions at once:

* mask = data ^ (data >> 8): byte i is 0 exactly when letter i equals
  letter i+1 (the position is inside a run), and nonzero at the last
  letter of every run.
* C has byte 255 at inside-a-run positions and 0 at run ends.
* The count digit for a run is built by adding, in parallel for every
  position, one indicator per threshold: A starts as the indicator
  "run length ending here is at least 2" and each step
  A = (A << 8) & (C << 8) raises the threshold by one (at least 3,
  at least 4, ...).  Adding A into a digit accumulator that starts at
  '1' therefore yields '1'..'9' for run lengths 1..9 and ':' as a
  placeholder for run lengths of 10 or more.  The loop stops early
  once no run reaches the next threshold.  Byte values stay below 59,
  so the parallel additions never carry into a neighbouring byte.
* Letters and digits at inside-a-run positions are zeroed, the two
  byte strings are interleaved into a template, and deleting the zero
  bytes compacts the template to exactly letter+digit per run.
* Each ':' placeholder (there is one per run of length >= 10) is then
  replaced by the true decimal count, found by scanning backwards to
  the previous run end.  Only those few runs need Python-level work.
"""

import os

# mask byte 0 (inside a run) -> 255, any nonzero byte (run end) -> 0.
_CONTINUATION = bytes([255] + [0] * 255)
# mask byte 0 (inside a run) -> 1, any nonzero byte (run end) -> 0.
_INSIDE = bytes([1] + [0] * 255)


def encode(data):
    """Return the run-length encoding of lowercase-letter bytes `data`."""
    n = len(data)
    if n == 0:
        return b""
    x = int.from_bytes(data, "little")
    mask = (x ^ (x >> 8)).to_bytes(n, "little")
    # Fast path for a single run (e.g. 900,000 copies of one letter):
    # the cheap first/middle/last probe almost always rules it out, and
    # when it passes, mask holding n-1 zero bytes confirms every
    # position is inside the one run.
    if data[0] == data[-1] == data[n >> 1] and mask.count(0) == n - 1:
        return data[:1] + str(n).encode()
    continuation = int.from_bytes(mask.translate(_CONTINUATION), "little")
    ones = int.from_bytes(b"\x01" * n, "little")

    # Parallel count digits: '1' plus one per threshold the run reaches.
    digit = 49 * ones  # '1' in every byte
    shifted = continuation << 8
    reached = shifted & ones  # run length ending here >= 2
    digit += reached
    for _threshold in range(3, 11):
        if not reached:
            break
        reached = (reached << 8) & shifted
        digit += reached

    run_end = continuation ^ (255 * ones)  # 255 at run ends, else 0
    letters = (x & run_end).to_bytes(n, "little")
    digits = (digit & run_end).to_bytes(n, "little")

    template = bytearray(2 * n)
    template[::2] = letters
    template[1::2] = digits
    joined = template.translate(None, delete=b"\x00")

    if 58 in digits:  # ':' placeholder: some run has length >= 10
        inside = mask.translate(_INSIDE)
        counts = []
        pos = 0
        while True:
            pos = digits.find(58, pos)
            if pos < 0:
                break
            # Previous run end is the last 0 in `inside` before pos;
            # rfind returns -1 when this run starts the line, which
            # makes pos - (-1) the correct length too.
            counts.append(str(pos - inside.rfind(0, 0, pos)).encode())
            pos += 1
        segments = joined.split(b":")
        pieces = [None] * (2 * len(segments) - 1)
        pieces[::2] = segments
        pieces[1::2] = counts
        joined = b"".join(pieces)
    return joined


def main():
    os.umask(0o022)
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    names = [name for name in os.listdir(input_dir) if name.endswith(".in")]
    if not names:
        names = os.listdir(input_dir)
    name = sorted(names)[0]
    with open(os.path.join(input_dir, name), "rb") as handle:
        data = handle.read()
    # Strip whatever line end is present (LF, CR LF, or none) so it is
    # never counted as a run.
    if data.endswith(b"\n"):
        data = data[:-1]
        if data.endswith(b"\r"):
            data = data[:-1]
    elif data.endswith(b"\r"):
        data = data[:-1]
    stem = name[:-3] if name.endswith(".in") else name
    out_path = os.path.join(output_dir, stem + ".out")
    with open(out_path, "wb") as handle:
        handle.write(encode(data))
        handle.write(b"\n")
    try:
        os.chmod(out_path, 0o644)
    except OSError:
        pass


if __name__ == "__main__":
    main()
