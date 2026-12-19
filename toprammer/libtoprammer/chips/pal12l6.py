"""
#    TOP2049 Open Source programming suite
#
#    PAL12L6 / PAL12L6A (MMI, National, TI): bipolar combinational PAL,
#    DIP20, 12 inputs, 6 active-low outputs -- functional READ ONLY.
#
#    The chip has no feedback, no registers and no output enables, so its
#    complete behaviour is a 4096-entry truth table: every combination of
#    the 12 inputs, sampling the 6 outputs. That works whether or not the
#    security fuse is blown. From the truth table a PAL12L6 JEDEC fuse map is
#    rebuilt (logically equivalent; individual fuses may differ from the
#    original), or, with -C gal16v8=1, a GAL16V8 JEDEC file that can be
#    programmed with chip ID gal16v8 as a pin-compatible replacement.
#
#    The same read checks a programmed GAL16V8 replacement: put it in the
#    socket as chip pal12l6 and compare the result with the saved file
#    (GUI "Verify", or tools/paltool.py compare).
#
#    Programming bipolar PAL fuses needs high-current pulses the TOP2049
#    can't deliver, so writing is not supported.
#
#    Pinout: inputs 1-9, 11, 12, 19; outputs 13-18 (active low);
#    GND 10; VCC 20.
#
#    This program is free software; you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation; either version 2 of the License, or
#    (at your option) any later version.
"""

from libtoprammer.chip import *
from libtoprammer.util import *
from libtoprammer.pal_logic import *
from libtoprammer import pal_logic


class Chip_PAL12L6(Chip):

	FUSE_FILE = pal_logic.Pal12l6FuseFile()	# used by the GUI fuse tab

	def __init__(self):
		Chip.__init__(self,
			      chipPackage = "DIP20",
			      chipPinVCC = PAL12L6.vcc,
			      chipPinGND = PAL12L6.gnd)

	def _opt(self, name, default):
		v = self.getChipOptionValue(name, None)
		return default if v is None else v

	def _zif(self, pin):
		return self.generator.getZifPinForPackagePin(pin)

	def _set(self, levels):
		new = self.outState
		for pin, val in levels.items():
			bit = 1 << (self._zif(pin) - 1)
			new = (new | bit) if val else (new & ~bit)
		changed = new ^ self.outState
		for i in range(6):
			if (changed >> (8 * i)) & 0xFF:
				self.top.cmdFPGAWrite(0x60 + i, (new >> (8 * i)) & 0xFF)
		self.outState = new

	def _powerOn(self):
		self.applyVPP(False)
		self.applyVCC(False)
		self.applyGND(False)
		self.top.cmdSetVCCVoltage(5)
		self.top.cmdEnableZifPullups(bool(self._opt("pullups", False)))
		self.outState = 0
		for i in range(6):
			self.top.cmdFPGAWrite(0x60 + i, 0)
		outEn = 0
		for p in PAL12L6.inputs:	# the FPGA drives inputs only
			outEn |= 1 << (self._zif(p) - 1)
		for i in range(6):
			self.top.cmdFPGAWrite(0x40 + i, (outEn >> (8 * i)) & 0xFF)
		self.applyGND(True)
		self.applyVCC(True)
		self.top.hostDelay(0.05)
		zo = [ self._zif(p) for p in PAL12L6.outputs ]
		regs = sorted({ 0x60 + (z - 1) // 8 for z in zo })
		self.outRegs = regs
		self.outMap = [ (regs.index(0x60 + (z - 1) // 8), (z - 1) % 8) for z in zo ]

	def _powerOff(self):
		self._set({ p: 0 for p in PAL12L6.inputs })
		self.applyVCC(False)
		self.applyGND(False)
		for i in range(6):
			self.top.cmdFPGAWrite(0x40 + i, 0)
		self.top.flushCommands()

	def shutdownChip(self):
		self.applyVCC(False)
		self.applyVPP(False)
		self.applyGND(False)
		self.top.cmdSetVCCVoltage(self.top.vcc.minVoltage())
		for i in range(6):
			self.top.cmdFPGAWrite(0x40 + i, 0)
		self.top.flushCommands()

	def _readTruthTable(self, label):
		nRegs = len(self.outRegs)
		perChunk = self.top.getBufferRegSize() // nRegs
		tt = []
		self.progressMeterInit(label, NVEC)
		v = 0
		while v < NVEC:
			n = min(perChunk, NVEC - v)
			for x in range(v, v + n):
				self._set({ p: (x >> i) & 1 for i, p in enumerate(PAL12L6.inputs) })
				for r in self.outRegs:
					self.top.cmdFPGARead(r)
			raw = self.top.cmdReadBufferReg(n * nRegs)
			for k in range(n):
				o = 0
				for j, (ri, b) in enumerate(self.outMap):
					o |= ((byte2int(raw[k * nRegs + ri]) >> b) & 1) << j
				tt.append(o)
			v += n
			self.progressMeter(v)
		self.progressMeterFinish()
		return tt

	def readTruthTable(self):
		self._powerOn()
		try:
			first = self._readTruthTable("Reading PAL12L6 (pass 1)")
			second = self._readTruthTable("Reading PAL12L6 (pass 2)")
		finally:
			self._powerOff()
		diff = [ v for v in range(NVEC) if first[v] != second[v] ]
		if diff:
			self.throwError("Two reads differ for %d of 4096 input combinations. "
				"Check the chip's seating and orientation (pin 1 at ZIF pin 15)." %
				len(diff))
		return first

	def readFuse(self):
		tt = self.readTruthTable()
		if all(o == 0x3F for o in tt):
			self.printWarning("All six outputs are high for every input combination: "
				"an unprogrammed PAL12L6, or no chip in the socket.")
		elif all(o == 0 for o in tt):
			self.printWarning("All outputs read low for every input combination. "
				"Check the chip is inserted the right way round.")
		terms = termsFromTruthTable(tt)
		for line in equations(terms):
			self.printInfo(line)
		if self._opt("gal16v8", False):
			gal = gal16v8FromTerms(terms)
			assert gal16v8Simulate(gal) == tt
			self.printInfo("Output: GAL16V8 JEDEC (simple mode), program it with chip ID gal16v8")
			return gal16v8Jedec(gal, [ "Equations (outputs active low):" ] + equations(terms))
		fuses = pal12l6Fuses(terms)
		assert pal12l6Simulate(fuses) == tt
		return pal12l6Jedec(fuses, terms)


_OPTIONS = (
	ChipOptionBool("gal16v8", "Return a GAL16V8 JEDEC replacement instead of a PAL12L6 fuse map"),
	ChipOptionBool("pullups", "Enable the ZIF pull-ups (default off)"),
)

ChipDescription(
	Chip_PAL12L6,
	bitfile = "unitest",
	chipID = "pal12l6",
	runtimeID = (8, 1),
	chipType = ChipDescription.TYPE_GAL,
	chipVendors = ("MMI", "National", "Texas Instruments", "AMD"),
	description = "PAL12L6 / PAL12L6A functional read (read only)",
	packages = ( ("DIP20", ""), ),
	comment = "READ ONLY, functional: all 4096 input combinations. Fuse read (-f) "
		  "gives a PAL12L6 JEDEC, or a GAL16V8 replacement with -C gal16v8=1.",
	chipOptions = _OPTIONS,
	maintainer = "Kris",
)
