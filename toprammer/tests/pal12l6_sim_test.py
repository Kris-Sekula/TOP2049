"""Offline test of the PAL12L6 functional reader (libtoprammer/chips/pal12l6.py),
the logic helpers (libtoprammer/pal_logic.py) and paltool.py.

  - pin-level PAL12L6 model behind a fake TOP2049: the FPGA must never drive
    an output or a supply pin
  - read -> PAL12L6 JEDEC and -> GAL16V8 JEDEC, both checked by simulation
  - a programmed GAL16V8 (simulated from its fuses) read as pal12l6 matches
  - functional compare finds a one-term difference
  - GAL16V8 encoder matches GALasm's examples/test16v8.jed fuse for fuse
    (all fuses except the 64-bit user signature, which holds the design name)

usage: python tests/pal12l6_sim_test.py <toprammer dir>"""
import sys, os, random, subprocess, tempfile
top = sys.argv[1] if len(sys.argv) > 1 else "."
sys.path.insert(0, top)
from libtoprammer.pal_logic import *
import libtoprammer.chips
from libtoprammer.chip import ChipDescription, AssignedChipOption
from libtoprammer.util import TOPException


class Layout:
	def __init__(s, top): s.ids = set()
	def setLayoutID(s, i): s.ids.add(i)
	def setLayoutMask(s, m):
		if m == 0: s.ids = set()
	def minVoltage(s): return 5

class Chip:
	"Combinational chip model: truth table, optional flaky output."
	def __init__(s, tt, flaky=False, absent=False):
		s.tt, s.flaky, s.absent, s.n = tt, flaky, absent, 0
	def outputs(s, top, pins):
		if s.absent or not (top.vcc.ids and top.gnd.ids):
			return 0x3F					# floating: reads high
		v = sum(pins[p] << i for i, p in enumerate(PAL12L6.inputs))
		o = s.tt[v]
		if s.flaky and v == 0x5A5:
			s.n += 1
			if s.n % 2: o ^= 4
		return o

class FakeTop:
	def __init__(s, chip):
		s.c, s.out, s.en, s.buf = chip, 0, 0, b""
		s.vcc, s.vpp, s.gnd = Layout(s), Layout(s), Layout(s)
		s.msgs = []; s.z = None
	def bind(s, chip):
		g = chip.getLayoutGenerator()
		s.z = {p: g.getZifPinForPackagePin(p) for p in range(1, 21)}
	def pins(s): return {p: (s.out >> (z - 1)) & 1 for p, z in s.z.items()}
	def getProgrammerType(s): return "TOP2049"
	def getForceLevel(s): return 0
	def getBufferRegSize(s): return 64
	def cmdFPGAWrite(s, addr, val):
		sh = 8 * (addr & 7)
		if 0x40 <= addr <= 0x45:
			s.en = (s.en & ~(0xFF << sh)) | (val << sh)
			if s.z:
				for p in PAL12L6.outputs + (PAL12L6.vcc, PAL12L6.gnd):
					assert not (s.en >> (s.z[p] - 1)) & 1, "FPGA drives pin %d" % p
		elif 0x60 <= addr <= 0x65:
			s.out = (s.out & ~(0xFF << sh)) | (val << sh)
	def cmdFPGARead(s, addr):
		sh = 8 * (addr & 7); v = (s.out >> sh) & 0xFF
		o = s.c.outputs(s, s.pins())
		for j, p in enumerate(PAL12L6.outputs):
			z = s.z[p]
			if (z - 1) // 8 == addr - 0x60:
				b = (z - 1) % 8
				v = (v & ~(1 << b)) | (((o >> j) & 1) << b)
		s.buf += bytes([v])
	def cmdReadBufferReg(s, n):
		d, s.buf = s.buf[:n], s.buf[n:]; assert len(d) == n; return d
	def cmdDelay(s, t): pass
	def hostDelay(s, t): pass
	def flushCommands(s, t=0): pass
	def cmdSetVCCVoltage(s, v): assert v <= 5.0
	def cmdSetVPPVoltage(s, v): pass
	def cmdEnableZifPullups(s, e): pass
	def printInfo(s, m): s.msgs.append(m)
	def printWarning(s, m): s.msgs.append("WARN " + m)
	def printDebug(s, m): pass
	def progressMeterInit(s, *a): pass
	def progressMeter(s, *a): pass
	def progressMeterFinish(s, *a): pass

def read(tt, opts=(), **kw):
	desc = ChipDescription.findOne("pal12l6")
	top = FakeTop(Chip(tt, **kw))
	chip = desc.chipImplClass.createInstance(top, desc, opts)
	top.bind(chip)
	return chip.readFuse(), top

random.seed(7)
def rcube():
	care = val = 0
	for i in range(NIN):
		if random.random() < 0.3:
			care |= 1 << i; val |= (random.random() < 0.5) << i
	return (care, val)

# A "programmed" PAL12L6: random product terms, every output used
terms = { pin: [ rcube() for _ in range(random.randint(1, PAL12L6.terms[pin][1])) ]
	  for pin in PAL12L6.outputs }
palFuses = pal12l6Fuses(terms)
tt = pal12l6Simulate(palFuses)
original = pal12l6Jedec(palFuses, terms, title="original")

# 1. read -> PAL12L6 JEDEC with the same behaviour
jed, topx = read(tt)
assert truthTableFromJedec(jed) == (tt, "PAL12L6")
assert any("/O13 =" in m for m in topx.msgs)
print("read -> PAL12L6 JEDEC: same behaviour as the chip for all 4096 inputs")
print("        " + "\n        ".join(m.split(": ", 1)[-1] for m in topx.msgs if "/O1" in m))

# 2. read with -C gal16v8=1 -> GAL16V8 JEDEC, same behaviour
gjed, _ = read(tt, (AssignedChipOption("gal16v8", "1"),))
assert truthTableFromJedec(gjed) == (tt, "GAL16V8")
gtt = gal16v8Simulate(jedecFuses(gjed)[0])
print("read -C gal16v8=1 -> GAL16V8 JEDEC: same behaviour")

# 3. the programmed GAL16V8 in the socket, read as pal12l6, matches the PAL
gread, _ = read(gtt)
h = ChipDescription.findOne("pal12l6").chipImplClass.FUSE_FILE
ok, why = h.compare(original, gread)
assert ok, why
ok, why = h.compare(gjed, gread)
assert ok, why
print("GAL16V8 replacement read back as pal12l6: matches the original PAL file")

# 4. a one-term difference is found and described
t2 = dict(terms); t2[15] = terms[15][:-1] + [ rcube() ]
other = pal12l6Jedec(pal12l6Fuses(t2), t2)
ok, why = h.compare(original, other)
assert not ok and "pin 15" in why, why
print("one changed term detected:", why.splitlines()[0])

# 5. GUI view text
_, text = h.normalize(original)
assert "PAL12L6 JEDEC file, 384 fuses" in text and "/O13 =" in text

# 6. blank chip / empty socket warning, unstable read rejected
_, topb = read([0x3F] * NVEC)
assert any("unprogrammed PAL12L6, or no chip" in m for m in topb.msgs)
try:
	read(tt, flaky=True); raise SystemExit("FAIL: unstable read accepted")
except TOPException as e:
	print("unstable read rejected:", str(e).split(": ", 1)[-1][:60], "...")
print("blank chip / empty socket warned")

# 7. GAL16V8 encoder vs GALasm (examples/test16v8.jed)
V = (1, 2, 3, 4, 5, 6, 7, 8)
def c(*lits):
	care = val = 0
	for l in lits:
		i = V.index(int(l.strip("/"))); care |= 1 << i
		if not l.startswith("/"): val |= 1 << i
	return (care, val)
outs = { 12: (True, V, [c("1", "2")]), 13: (False, V, [c("1", "2")]),
	 14: (True, V, [c("1"), c("2")]), 15: (False, V, [c("1"), c("2")]),
	 16: (True, V, [c("1", "/2"), c("/1", "2")]), 17: (True, V, [c("5", "/7"), c("6", "7")]),
	 18: (True, V, [c("/8")]), 19: (True, V, [c("1", "2"), c("1", "3"), c("2", "3")]) }
mine = gal16v8SimpleFuses(outs, inputPins=())
gold, n = jedecFuses(open(os.path.join(top, "examples", "test16v8.jed"), "rb").read())
diff = [ i for i in range(n) if mine[i] != gold[i] and not (2056 <= i < 2120) ]
assert n == 2194 and not diff, diff[:10]
print("GAL16V8 encoder matches GALasm's test16v8.jed (all 2130 non-signature fuses)")

# 8. paltool.py
d = tempfile.mkdtemp()
pj, gj = os.path.join(d, "pal.jed"), os.path.join(d, "gal.jed")
open(pj, "wb").write(original)
run = lambda *a: subprocess.run([sys.executable, os.path.join(top, "paltool.py")] + list(a),
				 capture_output=True, text=True, cwd=top)
r = run("gal16v8", pj, gj); assert r.returncode == 0, r.stdout + r.stderr
r = run("compare", pj, gj); assert r.returncode == 0 and "SAME" in r.stdout, r.stdout
open(os.path.join(d, "other.jed"), "wb").write(other)
r = run("compare", pj, os.path.join(d, "other.jed")); assert r.returncode == 2 and "DIFFERENT" in r.stdout
r = run("equations", gj); assert "/O13 =" in r.stdout
print("paltool.py: gal16v8, compare (same / different) and equations work")
print("PAL12L6 TESTS PASSED")
