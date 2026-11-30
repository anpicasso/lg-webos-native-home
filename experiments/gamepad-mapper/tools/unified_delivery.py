"""Build/verify Gamepad Mapper 0.2.0 OFFLINE; no TV or remote deployment."""
import argparse
import ast
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import delivery as model  # host-only historical parser/source checks; never shipped to TV

HOME = Path(__file__).resolve().parents[1]
INSTALLER = HOME / 'packaging/unified_install.py'
spec = importlib.util.spec_from_file_location('gamepad_admin', INSTALLER)
admin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(admin)
IPK = admin.APP + '_' + admin.VERSION + '_all.ipk'
BUNDLE = 'gamepad-mapper-' + admin.VERSION + '.py'


def sources(root):
    files = model.snapshot(root)
    model.require(model.meta(files) == admin.VERSION, 'expected app and service 0.2.0')
    # The packaged HTML is the source, not a template. Verify rather than reseal it.
    html = files['app/index.html'].decode('utf-8').replace('\r\n','\n').replace('\r','\n')
    hashes = []
    for tag in ('script','style'):
        blocks = re.findall('<'+tag+'>(.*?)</'+tag+'>',html,re.I|re.S)
        model.require(len(blocks) == 1,'CSP: expected exactly one inline '+tag)
        hashes.append("'sha256-"+base64.b64encode(hashlib.sha256(blocks[0].encode('utf-8')).digest()).decode('ascii')+"'")
    expected = "default-src 'none'; script-src %s; style-src %s; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'" % tuple(hashes)
    model.require(re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',html,re.I) == [expected],'CSP does not match the inline script/style')
    model.plain(root/'packaging', True)
    supervisor = model.source(root/'packaging/runtime_supervisor.py')
    tree = ast.parse(supervisor, feature_version=(3,8))
    model.require(any(isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'" for n in tree.body), 'supervisor lacks script entry point')
    payload = model.payload(files)
    payload[admin.SUPERVISOR] = supervisor
    return payload


def bundle(ipk):
    script = model.source(INSTALLER).replace(b'\r\n', b'\n')
    key = b'EMBEDDED = None  # builder appends a single verified IPK before calling main'
    model.require(script.count(key) == 1, 'installer template marker')
    data = script.replace(key, b'EMBEDDED = ' + repr(base64.b64encode(ipk)).encode('ascii'))
    ast.parse(data, feature_version=(3,8))
    return data


def verify(out, payload):
    model.plain(out, True)
    model.require({p.name for p in out.iterdir()} == {IPK, BUNDLE}, 'unexpected output inventory')
    ipk = model.source(out/IPK)
    found, _ = admin.inspect(ipk, model.sha(ipk))
    model.require({k:v for k,v in found.items() if k != admin.PK} == payload, 'IPK/source mismatch')
    data = model.source(out/BUNDLE)
    model.require(data == bundle(ipk), 'bundle/installer/IPK mismatch')
    return {IPK:model.sha(ipk), BUNDLE:model.sha(data)}


def build(out, payload):
    model.require(not os.path.lexists(out) or (not out.is_symlink() and out.is_dir() and not any(out.iterdir())), 'output exists; use an empty directory')
    npm = shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    model.require(npm, 'npm not found')
    with tempfile.TemporaryDirectory(prefix='gamepad-unified-') as temp:
        stage = Path(temp)
        for name, data in payload.items():
            dst = stage/('app/'+name[len(admin.AP):] if name.startswith(admin.AP) else 'service/'+name[len(admin.SP):])
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        output = stage/'output'
        output.mkdir()
        cmd = [npm,'exec','--offline','--yes','--package='+model.CLI,'--','ares-package']
        env = dict(os.environ, npm_config_offline='true',npm_config_update_notifier='false',npm_config_audit='false')
        version = subprocess.check_output(cmd+['--version'],cwd=stage,env=env,text=True)
        model.require(re.search(r'^Version: 3\.2\.6\s*$',version,re.M), 'unexpected CLI version')
        subprocess.run(cmd+['--no-minify','-o','output','app','service'],cwd=stage,env=env,check=True)
        (output/BUNDLE).write_bytes(bundle(model.source(output/IPK)))
        verify(output, payload)
        out.mkdir(parents=True,exist_ok=True)
        for name in (IPK,BUNDLE):
            with (out/name).open('xb') as f:
                f.write(model.source(output/name))
    return verify(out,payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('build','verify'))
    parser.add_argument('--root',type=Path,default=HOME)
    parser.add_argument('--out',type=Path,default=HOME/'dist-unified')
    args = parser.parse_args()
    result = (build if args.action=='build' else verify)(args.out.absolute(),sources(args.root.absolute()))
    print(json.dumps(result, sort_keys=True))

if __name__ == '__main__':
    main()
