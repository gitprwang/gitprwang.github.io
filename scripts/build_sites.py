"""Build both Jekyll targets, then validate the exact files to be published."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from validate_site import validate

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=['all', 'github', 'ustc'], default='all')
    args = parser.parse_args()
    os.chdir(ROOT)
    bundle = shutil.which('bundle') or shutil.which('bundle.bat')
    if not bundle:
        raise RuntimeError('Ruby/Bundler is not installed. Use the Build both sites GitHub Actions artifact, or install Ruby and run bundle install.')
    targets = ['github', 'ustc'] if args.target == 'all' else [args.target]
    for target in targets:
        config = '_config.yml' + (',_config.ustc.yml' if target == 'ustc' else '')
        subprocess.run([bundle, 'exec', 'jekyll', 'build', '--config', config,
                        '--destination', str(ROOT / '_site' / target)],
                       env=dict(os.environ, JEKYLL_ENV='production'), check=True)
        validate(ROOT / '_site' / target, target)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print('Build failed: {}'.format(exc), file=sys.stderr)
        sys.exit(1)
