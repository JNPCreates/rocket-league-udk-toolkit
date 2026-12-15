"""kismetwriter.py with one addition: references to objects that live in OTHER content packages (e.g. a ring
highlight MaterialInstanceConstant 'Farm_P.Farm_Assets.Materials.X' or a material another agent adds) resolve to an
existing import of the map, or create one (outer groups as Core.Package, class package Engine). kismetwriter itself
only knows exports of the map and script-package objects. Everything else is unchanged.

Usage: python -I kismet_write.py <base.udk> <kismet.t3d> <out.udk>
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '.')))
import kismetwriter  # noqa: E402
from classdb import ObjRef  # noqa: E402

CONTENT_CLASSES = {'material', 'materialinstanceconstant', 'materialinstance', 'texture2d', 'staticmesh', 'particlesystem', 'soundcue'}


class KismetWriterV2(kismetwriter.KismetWriter):
    def resolve_ref(self, cls, path, new):
        if '.' in path and path.split('.')[-1].lower() not in new:
            P = self.P
            i = P.find_import(path, cls) or P.find_import(path)
            if i:
                return self.C.ref(i)
            if cls.lower() in CONTENT_CLASSES and not P.find_export(path.split('.')[-1], cls):
                root = path.split('.')[0]
                try:
                    self.db.pkg(root)
                    is_script = True
                except Exception:
                    is_script = False
                if not is_script:
                    self.log('  new import %s %s' % (cls, path))
                    return ObjRef('I', path, cls, 'Engine')
        return kismetwriter.KismetWriter.resolve_ref(self, cls, path, new)


def main(argv):
    if len(argv) != 3:
        print(__doc__); return 2
    base, kis, out = argv
    if os.path.abspath(out).lower() == os.path.abspath(base).lower():
        raise SystemExit('refusing to overwrite the base map')
    kw = KismetWriterV2(base)
    kw.add_kismet(kis)
    data = kw.save(out)
    print('wrote %s (%d bytes, %d exports, %d imports, %d names)' % (out, len(data), len(kw.P.exports), len(kw.P.imports), len(kw.P.names)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
