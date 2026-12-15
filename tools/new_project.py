"""Create a per-map project folder from projects/_template.

Usage: python -I tools/new_project.py <MapName> [--prefix MM_]
Writes projects/<MapName>/ with PROJECT.md, DESIGN.md, STATUS.md, TESTING.md and the standard folders, and makes it
its own local git repo (the toolkit repo ignores projects/), so the map's generators, config and notes keep a history.
"""
import argparse, os, re, shutil, subprocess

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('name'); ap.add_argument('--prefix')
    a = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', a.name):
        raise SystemExit('map name: letters, digits and _ only, starting with a letter')
    dst = os.path.join(ROOT, 'projects', a.name)
    if os.path.exists(dst):
        raise SystemExit(f'already exists: {dst}')
    shutil.copytree(os.path.join(ROOT, 'projects', '_template'), dst)
    prefix = a.prefix or (''.join(c for c in a.name if c.isupper())[:3] or a.name[:2].upper()) + '_'
    for f in ('PROJECT.md', 'TESTING.md'):
        p = os.path.join(dst, f); s = open(p, encoding='utf-8').read()
        open(p, 'w', encoding='utf-8').write(s.replace('<MapName>', a.name).replace('<MM_>', prefix))
    with open(os.path.join(dst, '.gitignore'), 'w', encoding='utf-8') as f:
        f.write('builds/*.upk\ngenerated/\n*.udk\n*.upk\n__pycache__/\n')
    try:
        subprocess.run(['git', 'init', '-q', dst], check=True)
        git = 'local git repo (commit after each verified step; keep any remote private)'
    except (OSError, subprocess.CalledProcessError):
        git = 'git not found: no history for this project'
    print('created', dst, 'actor prefix', prefix, '-', git)


if __name__ == '__main__':
    main()
