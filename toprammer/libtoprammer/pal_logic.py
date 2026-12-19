"""
#    TOP2049 Open Source programming suite
#
#    Logic helpers for combinational PALs read functionally (no hardware here):
#
#      - PAL12L6 fuse map <-> truth table (JEDEC, 384 fuses)
#      - truth table -> minimal product terms (exact Quine-McCluskey + cover)
#      - truth table -> GAL16V8 simple-mode JEDEC (a pin-compatible replacement)
#      - GAL16V8 simple-mode JEDEC -> truth table (for functional compares)
#
#    Truth table: a list of 4096 ints. Index bit i is the level on PAL input
#    pin PAL12L6.inputs[i]; value bit j is the level on output pin
#    PAL12L6.outputs[j].
#
#    Fuse layouts:
#      PAL12L6 from MAME src/tools/jedutil.cpp (pal12l6pinfuserows /
#      pal12l6pinfusecolumns). JEDEC 0 = fuse intact (input connected),
#      1 = blown. Each input has a "low" column (connects the inverted input)
#      and a "high" column (connects the true input).
#      GAL16V8 simple mode (mode 1) from GALasm (PinToFuse16Mode1, ToOLMC).
#
#    This program is free software; you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation; either version 2 of the License, or
#    (at your option) any later version.
"""

import re
from itertools import combinations

from .util import TOPException


# ---------------------------------------------------------------------------
# PAL12L6
# ---------------------------------------------------------------------------

class _PAL12L6(object):
	name = "PAL12L6"
	pins = 20
	vcc, gnd = 20, 10
	inputs = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 19)	# truth-table bit order
	outputs = (13, 14, 15, 16, 17, 18)			# active low
	nrFuses = 384
	rowLen = 24
	# output pin -> (first fuse of first product term, number of terms)
	terms = { 18: (0, 4), 17: (96, 2), 16: (144, 2), 15: (192, 2),
		  14: (240, 2), 13: (288, 4) }
	# input pin -> (low column = /input, high column = input)
	cols = { 1: (3, 2), 2: (1, 0), 3: (5, 4), 4: (9, 8), 5: (11, 10),
		 6: (13, 12), 7: (15, 14), 8: (17, 16), 9: (21, 20),
		 11: (23, 22), 12: (19, 18), 19: (7, 6) }
PAL12L6 = _PAL12L6()
NIN = len(PAL12L6.inputs)
NVEC = 1 << NIN


def pal12l6Simulate(fuses):
	"PAL12L6 fuse list -> truth table."
	p = PAL12L6
	assert len(fuses) == p.nrFuses
	# Each product term as (care, val): input i must equal val bit i where
	# care bit i is set. A term with both columns of an input intact is
	# never true (input AND /input).
	outTerms = []
	for pin in p.outputs:
		base, n = p.terms[pin]
		cubes = []
		for t in range(n):
			row = base + t * p.rowLen
			care = val = 0
			dead = False
			for i, ipin in enumerate(p.inputs):
				lo, hi = p.cols[ipin]
				lo_c = fuses[row + lo] == 0	# /input connected
				hi_c = fuses[row + hi] == 0	# input connected
				if lo_c and hi_c:
					dead = True
					break
				if hi_c:
					care |= 1 << i; val |= 1 << i
				elif lo_c:
					care |= 1 << i
			if not dead:
				cubes.append((care, val))
		outTerms.append(cubes)
	tt = []
	for v in range(NVEC):
		o = 0
		for j, cubes in enumerate(outTerms):
			on = any((v & care) == val for care, val in cubes)
			if not on:		# active low: output high when no term is true
				o |= 1 << j
		tt.append(o)
	return tt


# ---------------------------------------------------------------------------
# Two-level minimisation
# ---------------------------------------------------------------------------

def _cubeMask(care, val, nvars=NIN):
	"Bitmask (Python int, bit m = minterm m) of the minterms in a cube."
	free = [ b for b in range(nvars) if not (care >> b) & 1 ]
	m = 0
	for k in range(1 << len(free)):
		x = val
		for i, b in enumerate(free):
			if (k >> i) & 1:
				x |= 1 << b
		m |= 1 << x
	return m

def _primes(onset, nvars=NIN):
	"Prime implicants (care, val) of the function with the given on-set."
	full = (1 << nvars) - 1
	level = { (full, m) for m in onset }
	primes = set()
	while level:
		nxt = set()
		used = set()
		for (care, val) in level:
			b = care
			while b:
				bit = b & -b
				b ^= bit
				if not (val & bit):
					partner = (care, val | bit)
					if partner in level:
						nxt.add((care & ~bit, val))
						used.add((care, val)); used.add(partner)
		primes |= level - used
		level = nxt
	return list(primes)

def minimise(onset, maxTerms, nvars=NIN):
	"""Smallest list of cubes (care, val) whose union is exactly the on-set,
	using at most maxTerms cubes. Returns None if it can't be done."""
	onset = sorted(set(onset))
	if not onset:
		return []
	if len(onset) == (1 << nvars):
		return [ (0, 0) ]			# tautology: one empty term
	target = 0
	for m in onset:
		target |= 1 << m
	primes = _primes(onset, nvars)
	masks = { c: _cubeMask(c[0], c[1], nvars) for c in primes }
	# essential primes: the only prime covering some minterm
	chosen, covered = [], 0
	for m in onset:
		bit = 1 << m
		cov = [ c for c in primes if masks[c] & bit ]
		if len(cov) == 1 and cov[0] not in chosen:
			chosen.append(cov[0]); covered |= masks[cov[0]]
	if covered == target:
		return chosen if len(chosen) <= maxTerms else None
	rest = [ c for c in primes if c not in chosen and masks[c] & ~covered & target ]
	# prefer big cubes first so small covers are found early
	rest.sort(key=lambda c: bin(c[0]).count("1"))
	for k in range(1, maxTerms - len(chosen) + 1):
		if len(rest) > 120 and k > 3:
			break				# would take too long; caller reports
		for combo in combinations(rest, k):
			m = covered
			for c in combo:
				m |= masks[c]
			if m == target:
				return chosen + list(combo)
	return None


def termsFromTruthTable(tt):
	"""Per PAL12L6 output pin: list of cubes forming the product terms
	(output pin is LOW when any term is true). Raises if a function needs
	more terms than that output has."""
	p = PAL12L6
	res = {}
	for j, pin in enumerate(p.outputs):
		onset = [ v for v in range(NVEC) if not (tt[v] >> j) & 1 ]	# output low
		cubes = minimise(onset, p.terms[pin][1])
		if cubes is None:
			raise TOPException("Output pin %d needs more than %d product terms. "
				"The read is probably unreliable (check the chip's seating), or "
				"the chip is not a PAL12L6." % (pin, p.terms[pin][1]))
		res[pin] = cubes
	return res


# ---------------------------------------------------------------------------
# PAL12L6 fuse map from product terms
# ---------------------------------------------------------------------------

def pal12l6Fuses(terms):
	"terms: {output pin: [(care, val), ...]} -> 384-entry fuse list."
	p = PAL12L6
	fuses = [ 0 ] * p.nrFuses		# intact everywhere: unused terms are false
	for pin, cubes in terms.items():
		base, n = p.terms[pin]
		assert len(cubes) <= n
		for t, (care, val) in enumerate(cubes):
			row = base + t * p.rowLen
			for i, ipin in enumerate(p.inputs):
				lo, hi = p.cols[ipin]
				if (care >> i) & 1:
					if (val >> i) & 1:
						fuses[row + lo] = 1	# keep input, blow /input
					else:
						fuses[row + hi] = 1	# keep /input, blow input
				else:
					fuses[row + lo] = fuses[row + hi] = 1
	return fuses


def termText(cube, names=None):
	care, val = cube
	if care == 0:
		return "VCC"
	lits = []
	for i, ipin in enumerate(PAL12L6.inputs):
		if (care >> i) & 1:
			n = names[ipin] if names else "I%d" % ipin
			lits.append(n if (val >> i) & 1 else "/" + n)
	return " * ".join(lits)

def equations(terms, names=None):
	"PALASM / GALasm style equations, one per output pin."
	out = []
	for pin in PAL12L6.outputs:
		cubes = terms[pin]
		lhs = "/" + (names[pin] if names else "O%d" % pin)
		if not cubes:
			out.append("%s = GND" % lhs)
		else:
			out.append("%s = %s" % (lhs, " + ".join(termText(c, names) for c in cubes)))
	return out


# ---------------------------------------------------------------------------
# JEDEC
# ---------------------------------------------------------------------------

def jedecChecksum(fuses):
	s = 0
	for i in range(0, len(fuses), 8):
		byte = 0
		for j, b in enumerate(fuses[i:i + 8]):
			byte |= (b & 1) << j
		s += byte
	return s & 0xFFFF

def _jedec(fuses, pins, header, notes, rows):
	lines = [ "\x02" ] + header + [ "N %s*" % n for n in notes ] + \
		[ "QP%d*" % pins, "QF%d*" % len(fuses), "F0*", "G0*" ]
	for addr, n in rows:
		lines.append("L%05d %s*" % (addr, "".join(str(b) for b in fuses[addr:addr + n])))
	lines.append("C%04X*" % jedecChecksum(fuses))
	body = "\r\n".join(lines) + "\r\n\x03"
	return (body + "%04X\r\n" % (sum(body.encode("ascii")) & 0xFFFF)).encode("ascii")

def pal12l6Jedec(fuses, terms=None, title="PAL12L6 functional readout"):
	notes = []
	if terms is not None:
		notes += [ "Equations (outputs active low):" ] + equations(terms)
	notes.append("Fuse map rebuilt from a functional read: logically equivalent "
		     "to the original, the individual fuses may differ.")
	rows = [ (a, PAL12L6.rowLen) for a in range(0, PAL12L6.nrFuses, PAL12L6.rowLen) ]
	return _jedec(fuses, PAL12L6.pins, [ "%s*" % title, "N DEVICE PAL12L6*" ], notes, rows)


def jedecFuses(data):
	"""Parse any JEDEC file -> (fuse list, declared fuse count). Fuses not
	listed take the F default."""
	text = bytes(data).decode("ascii", "replace")
	if "\x02" in text:
		text = text[text.find("\x02") + 1:]
	if "\x03" in text:
		text = text[:text.find("\x03")]
	fields = [ f.strip() for f in text.split("*")[1:] ]
	n = None; default = 0
	for f in fields:
		if f.startswith("QF"):
			n = int(re.sub(r"\s", "", f[2:]))
		elif f.startswith("F") and re.fullmatch(r"F\s*[01]", f):
			default = int(f[1:].strip())
	if n is None:
		raise TOPException("JEDEC file has no QF (fuse count) field")
	fuses = [ default ] * n
	for f in fields:
		if f.startswith("L"):
			m = re.match(r"L\s*(\d+)\s+([01\s]+)$", f, re.S)
			if not m:
				raise TOPException("JEDEC: bad L field: %r" % f[:40])
			a = int(m.group(1)); bits = re.sub(r"\s", "", m.group(2))
			if a + len(bits) > n:
				raise TOPException("JEDEC: fuse %d out of range" % (a + len(bits) - 1))
			for i, b in enumerate(bits):
				fuses[a + i] = int(b)
	return fuses, n


# ---------------------------------------------------------------------------
# GAL16V8 simple mode (mode 1) as a PAL12L6 replacement
# ---------------------------------------------------------------------------

GAL16V8_FUSES = 2194
_G_COL = { 1: 2, 2: 0, 3: 4, 4: 8, 5: 12, 6: 16, 7: 20, 8: 24, 9: 28,
	   11: 30, 12: 26, 13: 22, 14: 18, 17: 14, 18: 10, 19: 6 }	# PinToFuse16Mode1
_G_XOR, _G_UES, _G_AC1, _G_PTD, _G_SYN, _G_AC0 = 2048, 2056, 2120, 2128, 2192, 2193

def _gRow(pin):
	"First product term of the OLMC driving output pin 12..19 (ToOLMC)."
	return (19 - pin) * 8

def gal16v8SimpleFuses(outputs, inputPins):
	"""outputs: {pin: (activeHigh, [cubes over 'vars'])}, vars = list of input
	pins giving the bit order of the cubes. inputPins: OLMC pins (12..19) used
	as inputs. Returns the 2194-entry GAL16V8 fuse list, mode 1 (simple)."""
	fuses = [ 1 ] * 2048 + [ 0 ] * (GAL16V8_FUSES - 2048)
	for k in range(64):
		fuses[_G_PTD + k] = 1			# all product terms enabled
	fuses[_G_SYN], fuses[_G_AC0] = 1, 0	# mode 1
	for pin in inputPins:
		if pin in (15, 16):
			raise TOPException("GAL16V8 simple mode can't use pin %d as an input" % pin)
		fuses[_G_AC1 + 19 - pin] = 1
	for pin, (activeHigh, vars_, cubes) in outputs.items():
		if len(cubes) > 8:
			raise TOPException("GAL16V8: output %d needs %d terms (max 8)" % (pin, len(cubes)))
		fuses[_G_XOR + 19 - pin] = 1 if activeHigh else 0
		base = _gRow(pin)
		for t in range(8):
			row = (base + t) * 32
			if t >= len(cubes):
				for c in range(32):
					fuses[row + c] = 0	# unused term: never true
				continue
			care, val = cubes[t]
			for i, ipin in enumerate(vars_):
				if (care >> i) & 1:
					col = _G_COL[ipin] + (0 if (val >> i) & 1 else 1)
					fuses[row + col] = 0
	return fuses

def gal16v8FromTerms(terms):
	"PAL12L6 product terms -> GAL16V8 simple-mode fuse list (pin compatible)."
	outs = { pin: (False, PAL12L6.inputs, cubes) for pin, cubes in terms.items() }
	return gal16v8SimpleFuses(outs, inputPins=(12, 19))

def gal16v8Jedec(fuses, notes=()):
	rows = [ (a, 32) for a in range(0, 2048, 32) ] + \
	       [ (_G_XOR, 8), (_G_UES, 64), (_G_AC1, 8), (_G_PTD, 64), (_G_SYN, 1), (_G_AC0, 1) ]
	return _jedec(fuses, 20, [ "GAL16V8 replacement for PAL12L6*", "N DEVICE GAL16V8*" ],
		      list(notes), rows)

def gal16v8Simulate(fuses):
	"""GAL16V8 mode-1 fuse list used as a PAL12L6 (inputs 1-9, 11, 12, 19;
	outputs 13-18) -> truth table in PAL12L6 order."""
	if len(fuses) != GAL16V8_FUSES:
		raise TOPException("not a GAL16V8 fuse map")
	if not (fuses[_G_SYN] == 1 and fuses[_G_AC0] == 0):
		raise TOPException("GAL16V8 file is not in simple (mode 1) configuration, "
				   "so it can't stand in for a PAL12L6")
	for pin in (12, 19):
		if not fuses[_G_AC1 + 19 - pin]:
			raise TOPException("GAL16V8 file uses pin %d as an output; a PAL12L6 "
					   "replacement needs it as an input" % pin)
	inv = { col: pin for pin, col in _G_COL.items() }
	inIdx = { pin: i for i, pin in enumerate(PAL12L6.inputs) }
	outTerms = []
	for pin in PAL12L6.outputs:
		if fuses[_G_AC1 + 19 - pin]:
			raise TOPException("GAL16V8 file configures pin %d as an input, not an output" % pin)
		activeHigh = fuses[_G_XOR + 19 - pin] == 1
		cubes = []
		for t in range(8):
			k = _gRow(pin) + t
			if not fuses[_G_PTD + k]:
				continue
			row = k * 32
			care = val = 0; dead = False
			for c in range(0, 32, 2):
				t_c, f_c = fuses[row + c] == 0, fuses[row + c + 1] == 0
				if not (t_c or f_c):
					continue
				ipin = inv[c]
				if ipin not in inIdx:
					raise TOPException("GAL16V8 term for pin %d uses output pin %d "
							   "as feedback; not a PAL12L6 equivalent" % (pin, ipin))
				if t_c and f_c:
					dead = True; break
				i = inIdx[ipin]
				care |= 1 << i
				if t_c:
					val |= 1 << i
			if not dead:
				cubes.append((care, val))
		outTerms.append((activeHigh, cubes))
	tt = []
	for v in range(NVEC):
		o = 0
		for j, (ah, cubes) in enumerate(outTerms):
			s = any((v & care) == val for care, val in cubes)
			if s == ah:
				o |= 1 << j
		tt.append(o)
	return tt


# ---------------------------------------------------------------------------
# Any supported file -> truth table, and compares
# ---------------------------------------------------------------------------

def truthTableFromJedec(data):
	"(truth table, device name) from a PAL12L6 or GAL16V8 JEDEC file."
	fuses, n = jedecFuses(data)
	if n == PAL12L6.nrFuses:
		return pal12l6Simulate(fuses), "PAL12L6"
	if n == GAL16V8_FUSES:
		return gal16v8Simulate(fuses), "GAL16V8"
	raise TOPException("JEDEC file has %d fuses: expected a PAL12L6 (384) or "
			   "GAL16V8 (2194) file" % n)

def describeDifferences(want, got, maxList=8):
	"Human readable list of differing input vectors."
	bad = [ v for v in range(NVEC) if want[v] != got[v] ]
	if not bad:
		return 0, ""
	pins = PAL12L6.inputs
	lines = []
	for v in bad[:maxList]:
		ins = " ".join("%d=%d" % (p, (v >> i) & 1) for i, p in enumerate(pins))
		diffPins = [ "%d" % PAL12L6.outputs[j] for j in range(6)
			     if ((want[v] ^ got[v]) >> j) & 1 ]
		lines.append("inputs %s: output pin %s differs" % (ins, ",".join(diffPins)))
	perPin = []
	for j, pin in enumerate(PAL12L6.outputs):
		c = sum(1 for v in bad if ((want[v] ^ got[v]) >> j) & 1)
		if c:
			perPin.append("pin %d: %d" % (pin, c))
	head = "%d of 4096 input combinations differ (%s)" % (len(bad), ", ".join(perPin))
	return len(bad), head + "\n  " + "\n  ".join(lines)


class Pal12l6FuseFile(object):
	"""Fuse-buffer handler used by the GUI for chip pal12l6: accepts a
	PAL12L6 or GAL16V8 (simple mode) JEDEC file, shows the equations, and
	compares files with the chip by behaviour, not by fuse bits."""

	def normalize(self, image):
		"Returns (file bytes to keep, text to show). Raises on bad files."
		tt, dev = truthTableFromJedec(image)
		terms = termsFromTruthTable(tt)
		fuses, n = jedecFuses(image)
		text = [ "%s JEDEC file, %d fuses, fuse checksum %04X" % (dev, n, jedecChecksum(fuses)), "",
			 "Behaviour as a PAL12L6 (outputs active low):" ]
		text += [ "  " + e for e in equations(terms) ]
		text += [ "", "Inputs: pins 1-9, 11, 12, 19.  Outputs: pins 13-18.",
			  "Verify compares the chip's behaviour for all 4096 input combinations",
			  "with this file, so a PAL12L6 file and a GAL16V8 replacement file both work." ]
		if dev == "PAL12L6":
			text += [ "", "PAL12L6 fuse rows (0 = intact, 1 = blown):" ]
			for pin in PAL12L6.outputs:
				base, cnt = PAL12L6.terms[pin]
				for t in range(cnt):
					a = base + t * PAL12L6.rowLen
					text.append("  %03d-%03d  pin %d term %d  %s" % (a, a + 23, pin, t + 1,
						"".join(str(b) for b in fuses[a:a + 24])))
		return bytes(image), "\n".join(text)

	def compare(self, bufferImage, chipImage):
		want, _ = truthTableFromJedec(bufferImage)
		got, _ = truthTableFromJedec(chipImage)
		n, why = describeDifferences(want, got)
		return (n == 0, why)
