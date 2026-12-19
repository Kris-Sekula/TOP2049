"""Offline test of libtoprammer/chips/prom74s288.py against a pin-level
74S288 model (32 x 8, three-state outputs enabled by /G) behind a fake TOP2049.
usage: python tests/prom74s288_sim_test.py <toprammer dir>"""
import sys, random
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
from libtoprammer.chips.prom74s288 import *
from libtoprammer.chip import ChipDescription
from libtoprammer.util import TOPException

P = Chip_PROM74S288
class Layout:
	def __init__(s, top): s.ids = set()
	def setLayoutID(s, i): s.ids.add(i)
	def setLayoutMask(s, m):
		if m == 0: s.ids = set()
	def minVoltage(s): return 5

class Prom:
	def __init__(s, mem, flaky=False): s.mem, s.flaky, s.n = mem, flaky, 0
	def outputs(s, top, pins):
		if not (top.vcc.ids and top.gnd.ids) or pins[P.PIN_CE]:
			return None				# high impedance
		a = sum(pins[p] << i for i, p in enumerate(P.PIN_A))
		v = s.mem[a]
		if s.flaky and a == 0x13 and top.chunks % 2:	# differs between passes
			v ^= 0x40
		return v

class FakeTop:
	def __init__(s, prom):
		s.prom, s.out, s.en, s.buf = prom, 0, 0, b""
		s.vcc, s.vpp, s.gnd = Layout(s), Layout(s), Layout(s); s.msgs = []; s.chunks = 0
	def bind(s, chip):
		g = chip.getLayoutGenerator()
		s.z = {p: g.getZifPinForPackagePin(p) for p in range(1, 17)}
	def pins(s): return {p: (s.out >> (z - 1)) & 1 for p, z in s.z.items()}
	def getProgrammerType(s): return "TOP2049"
	def getForceLevel(s): return 0
	def getBufferRegSize(s): return 64
	def cmdFPGAWrite(s, addr, val):
		sh = 8 * (addr & 7)
		if 0x40 <= addr <= 0x45:
			s.en = (s.en & ~(0xFF << sh)) | (val << sh)
			for d in P.PIN_D + (16, 8):
				assert not (s.en >> (s.z[d] - 1)) & 1, "FPGA drives pin %d" % d
		elif 0x60 <= addr <= 0x65:
			s.out = (s.out & ~(0xFF << sh)) | (val << sh)
	def cmdFPGARead(s, addr):
		sh = 8 * (addr & 7); v = (s.out >> sh) & 0xFF
		q = s.prom.outputs(s, s.pins())
		for i, p in enumerate(P.PIN_D):
			z = s.z[p]
			if (z - 1) // 8 == addr - 0x60:
				b = (z - 1) % 8
				bit = 1 if q is None else (q >> i) & 1
				v = (v & ~(1 << b)) | (bit << b)
		s.buf += bytes([v])
	def cmdReadBufferReg(s, n):
		s.chunks += 1
		d, s.buf = s.buf[:n], s.buf[n:]; assert len(d) == n; return d
	def cmdDelay(s, t): pass
	def hostDelay(s, t): pass
	def flushCommands(s, t=0): pass
	def cmdSetVCCVoltage(s, v): assert v <= 5.0
	def cmdSetVPPVoltage(s, v): assert v <= 5.0
	def cmdEnableZifPullups(s, e): pass
	def printInfo(s, m): s.msgs.append(m)
	def printWarning(s, m): s.msgs.append("WARN " + m)
	def printDebug(s, m): pass
	def progressMeterInit(s, *a): pass
	def progressMeter(s, *a): pass
	def progressMeterFinish(s, *a): pass

def run(mem, flaky=False):
	desc = ChipDescription.findOne("74s288")
	top = FakeTop(Prom(mem, flaky))
	chip = desc.chipImplClass.createInstance(top, desc, ()); top.bind(chip)
	return chip.readEEPROM(), top

mem = [random.randint(0, 255) for _ in range(32)]
img, top = run(mem)
assert list(bytearray(img)) == mem and len(img) == 32, (list(img), mem)
print("random contents read back exactly (32 bytes):", top.msgs[-1].split(": ", 1)[-1])
img, top = run([0] * 32)
assert list(bytearray(img)) == [0] * 32 and "blank" in top.msgs[-1]
print("blank PROM reported:", top.msgs[-1].split(": ", 1)[-1])
img, top = run([0xFF] * 32)
assert "WARN" in top.msgs[-1] and "chip inserted" in top.msgs[-1]
print("all-FF (empty socket?) warned")
try:
	run(mem, flaky=True); raise SystemExit("FAIL: unstable read accepted")
except TOPException as e:
	print("unstable read rejected:", str(e).split(": ", 1)[-1])
assert not ChipDescription.findOne("74s288").chipImplClass.chipSupportsAttr("writeEEPROM")
assert ChipDescription.findOne("mh74s571").chipID == "mh74s571"
print("74S288 TESTS PASSED")
