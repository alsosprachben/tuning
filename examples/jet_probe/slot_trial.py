"""run a probe with a TUNING SLOT on the open stops named in SLOT (comma list): Audsley's rule for string pipes --
the slot begins one diameter below the top, as wide as the mouth is high, SLOTLEN diameters long (his "not as a rule
exceed the diameter"); a side hole of the slot's area in shunt (Rucz 2015 ch. 6-7: the woodwind tonehole's circuit):
   SLOT=a_violin8 SLOTLEN=0.7 python3 slot.py script.py args..."""
import sys, runpy, os, math
sys.path[:0] = ["examples", "examples/jet_probe", "."]
import fluepipe_sim as F
PI = F.PI
names = os.environ.get("SLOT", "").split(","); SL = float(os.environ.get("SLOTLEN", "0.7"))
_s = F._sections
def sections(g, L):
    s = g["s"]
    if g["end"] != "open" or g.get("harm") or not any(F.STOPS.get(n) is s or F.STOPS.get(n) == s for n in names):
        return _s(g, L)
    D = 2 * g["a"]; hS = SL * D; wS = min(g["W"], 0.9 * D); b = math.sqrt(wS * hS / math.pi)
    up = D + hS / 2
    wood = bool(s.get("wood", False))
    return [PI.cylinder(max(L - up, 0.1 * L), g["a"], wood=wood), PI.hole(F.VENT_WALL_M + 0.82 * b, b),
            PI.cylinder(up, g["a"], wood=wood)], ("open",)
F._sections = sections
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
