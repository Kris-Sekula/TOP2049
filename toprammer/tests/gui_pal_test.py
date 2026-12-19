"""Headless test: the GUI fuse tab for chip pal12l6 (load a PAL12L6 or
GAL16V8 JEDEC file, show the equations, verify by behaviour).

usage: python tests/gui_pal_test.py <toprammer dir>"""
import os, sys, importlib.machinery, importlib.util
os.environ["QT_QPA_PLATFORM"] = "offscreen"
top = sys.argv[1]; sys.path.insert(0, top)
loader = importlib.machinery.SourceFileLoader("tgui", os.path.join(top, "toprammer-gui"))
spec = importlib.util.spec_from_loader("tgui", loader); g = importlib.util.module_from_spec(spec)
sys.argv = ["toprammer-gui"]; loader.exec_module(g)
from PyQt6.QtWidgets import QApplication, QWidget
from libtoprammer.chip import ChipDescription
from libtoprammer.pal_logic import *
app = QApplication.instance() or QApplication([])

class FakeConsole:
	def __init__(s): s.msgs = []
	def showMessage(s, m, bold=False): s.msgs.append(m)
	def setStatus(s, st): pass
class FakeMain(QWidget):
	def __init__(s):
		QWidget.__init__(s); s.currentChipDescription = None; s.console = FakeConsole()

mw = FakeMain()
tabs = g.BufferTabWidget(mw)
mw.currentChipDescription = ChipDescription.findOne("pal12l6")
tabs.setupBuffers(g.Chip.SUPPORT_FUSEREAD)
fb = tabs.fuseBuffer

terms = { 13: [(0b11, 0b01)], 14: [(1 << 4, 0)], 15: [], 16: [(1 << 11, 1 << 11), (1, 1)],
	  17: [(0, 0)], 18: [(0b1100, 0b1000), (1 << 9, 0), (3 << 5, 1 << 5), (1 << 10, 0)] }
pal = pal12l6Jedec(pal12l6Fuses(terms), terms)
gal = gal16v8Jedec(gal16v8FromTerms(terms))

assert fb.setRawData(pal)
txt = fb.galView.toPlainText()
assert fb.galView.isVisibleTo(fb) and not fb.bitsAreaScroll.isVisibleTo(fb)
assert "PAL12L6 JEDEC file, 384 fuses" in txt and "/O17 = VCC" in txt and "/O15 = GND" in txt, txt
print("fuse tab shows PAL12L6 file:", [l.strip() for l in txt.splitlines() if l.strip().startswith("/O13")][0])

# verify: chip read of a GAL16V8 replacement against the PAL file -> pass
assert tabs.verifyBuffers({"fusebits": gal}), mw.console.msgs
# verify against a different chip -> fail with a description
t2 = dict(terms); t2[14] = [(1 << 4, 1 << 4)]
assert not tabs.verifyBuffers({"fusebits": pal12l6Jedec(pal12l6Fuses(t2), t2)})
assert "pin 14" in mw.console.msgs[-1], mw.console.msgs[-1]
print("verify: GAL replacement passes; changed output reported:", mw.console.msgs[-1].strip()[:90])

# a GAL16V8 file can be loaded too
assert fb.setRawData(gal) and "GAL16V8 JEDEC file, 2194 fuses" in fb.galView.toPlainText()
print("GAL16V8 file accepted in the pal12l6 fuse tab")
print("GUI PAL TESTS PASSED")
