"""
#    TOP2049 Open Source programming suite
#
#    74S288 / DM74S288 / SN74S288 / N82S123 bipolar PROM, 32 x 8, DIP16,
#    three-state outputs -- READ ONLY
#
#    Same reader as the 74S571 (generic "unitest" FPGA configuration): the
#    FPGA drives A0-A4 and /G and only samples Q0-Q7. A blank PROM reads
#    all 00; programming blows fuses to make bits read 1. Blowing fuses
#    needs raised voltages and high-current pulses the TOP2049 can't
#    deliver, so writing is not supported.
#
#    Image: 32 bytes, byte n = address n, Q0 = bit 0.
#
#    Pinout (74S288 / 82S123):
#      1 Q0   2 Q1   3 Q2   4 Q3   5 Q4   6 Q5   7 Q6   8 GND
#      9 Q7  10 A0  11 A1  12 A2  13 A3  14 A4  15 /G  16 VCC
#
#    This program is free software; you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation; either version 2 of the License, or
#    (at your option) any later version.
"""

from libtoprammer.chip import *
from libtoprammer.util import *
from libtoprammer.chips.prom74s571 import Chip_PROM74S571


class Chip_PROM74S288(Chip_PROM74S571):
	PIN_A = (10, 11, 12, 13, 14)			# A0..A4
	PIN_D = (1, 2, 3, 4, 5, 6, 7, 9)		# Q0..Q7
	PIN_CE = 15					# /G, output enable, active low
	SIZE = 32
	BITS = 8

	def _addrPins(self):
		return list(self.PIN_A)


ChipDescription(
	Chip_PROM74S288,
	bitfile = "unitest",
	chipID = "74s288",
	runtimeID = (8, 1),
	chipType = ChipDescription.TYPE_EPROM,
	chipVendors = ("Texas Instruments", "National", "Signetics"),
	description = "74S288 / DM74S288 / 82S123 bipolar PROM 32x8 (read only)",
	packages = ( ("DIP16", ""), ),
	comment = "READ ONLY. 32 bytes. Blank = all 00. Programming needs raised "
		  "voltages / high-current pulses the TOP2049 lacks.",
	chipOptions = ( ChipOptionBool("pullups", "Enable the ZIF pull-ups (default off)"), ),
	maintainer = "Kris",
)
