#!/usr/bin/env python3
"""
paltool - offline helper for PAL12L6 functional reads (no programmer needed)

  python paltool.py equations FILE.jed
      Print the equations of a PAL12L6 or GAL16V8 (simple mode) JEDEC file.

  python paltool.py gal16v8 IN.jed OUT.jed
      Convert a PAL12L6 JEDEC file (from toprammer -c pal12l6 -f, or from any
      programmer) into a GAL16V8 JEDEC file: a pin-compatible replacement
      you can program with  toprammer -c gal16v8 -F OUT.jed

  python paltool.py compare A.jed B.jed
      Compare two files by behaviour (all 4096 input combinations), e.g. a
      saved PAL12L6 read against a read of the programmed GAL16V8.

Copyright (c) 2026, licensed under the GNU General Public License v2 or later.
"""

import sys
from libtoprammer.util import TOPException
from libtoprammer.pal_logic import *


def load(path):
	with open(path, "rb") as f:
		return f.read()

def main(argv):
	if len(argv) < 3 or argv[1] not in ("equations", "gal16v8", "compare"):
		print(__doc__.strip())
		return 1
	cmd = argv[1]
	try:
		if cmd == "equations":
			tt, dev = truthTableFromJedec(load(argv[2]))
			print("%s file %s, behaviour as a PAL12L6 (outputs active low):" % (dev, argv[2]))
			for e in equations(termsFromTruthTable(tt)):
				print("  " + e)
			return 0
		if cmd == "gal16v8":
			if len(argv) != 4:
				print(__doc__.strip()); return 1
			tt, dev = truthTableFromJedec(load(argv[2]))
			terms = termsFromTruthTable(tt)
			gal = gal16v8FromTerms(terms)
			if gal16v8Simulate(gal) != tt:
				raise TOPException("internal error: GAL16V8 file doesn't match the input")
			with open(argv[3], "wb") as f:
				f.write(gal16v8Jedec(gal, [ "Converted from %s" % argv[2],
					"Equations (outputs active low):" ] + equations(terms)))
			print("Wrote %s (GAL16V8, simple mode). Same behaviour as %s for all "
			      "4096 input combinations." % (argv[3], argv[2]))
			print("Program it with:  python toprammer -c gal16v8 -F %s" % argv[3])
			return 0
		if cmd == "compare":
			if len(argv) != 4:
				print(__doc__.strip()); return 1
			a, da = truthTableFromJedec(load(argv[2]))
			b, db = truthTableFromJedec(load(argv[3]))
			n, why = describeDifferences(a, b)
			if n == 0:
				print("SAME behaviour: %s (%s) and %s (%s) agree for all 4096 input "
				      "combinations." % (argv[2], da, argv[3], db))
				return 0
			print("DIFFERENT: " + why)
			return 2
	except (TOPException, IOError) as e:
		print("Error: %s" % e)
		return 1

if __name__ == "__main__":
	sys.exit(main(sys.argv))
