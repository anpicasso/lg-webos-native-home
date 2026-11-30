"""Entrega local de Gamepad Mapper for webOS. No instala paquetes ni se conecta a la TV."""
import argparse
import ast
import base64
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zlib

APP = 'org.homebrew.gamepadmapper'
SERVICE = APP + '.service'
AP = 'usr/palm/applications/' + APP + '/'
SP = 'usr/palm/services/' + SERVICE + '/'
PK = 'usr/palm/packages/' + APP + '/packageinfo.json'
HOME = Path(__file__).resolve().parents[1]
CLI = '@webos-tools/cli@3.2.6'
LIMIT = 12 * 1024 * 1024
ALLOW = {'app': {'appinfo.json'}, 'service': {'package.json','services.json'}}
EXCLUDE = {'test','tests','__pycache__','.pytest_cache','.git','node_modules'}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(files):
    return {k: sha(v) for k,v in sorted(files.items())}


def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, 'campo duplicado: ' + k)
        out[k] = v
    return out


def decode(blob):
    return json.loads(blob.decode('utf-8'), object_pairs_hook=unique)


def plain(path, directory=False):
    s = path.lstat()
    require(not getattr(s, 'st_file_attributes', 0) & 1024 and not path.is_symlink() and
            (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)), 'ruta no regular: ' + str(path))


def source(path):
    plain(path)
    require(path.stat().st_size <= LIMIT, 'archivo excesivo')
    blob = path.read_bytes()
    require(not re.search(rb'-----BEGIN [^-\r\n]*PRIVATE KEY-----', blob), 'clave privada: ' + str(path))
    return blob


class HtmlAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script','img') and attrs.get('src'):
            self.paths.append(attrs['src'])
        if tag == 'link' and attrs.get('rel') in ('icon','stylesheet') and attrs.get('href'):
            self.paths.append(attrs['href'])


def reachable(area, files):
    # No resolver de paquetes, red, traversal, imports dinámicos ni adivinación de recursos.
    if area == 'app':
        item = decode(files['app/appinfo.json'])
        todo = ['appinfo.json'] + [item[k] for k in ('main','icon','largeIcon') if k in item]
        suffixes = {'.html','.png','.js','.css'}
    else:
        todo = ['package.json','services.json',decode(files['service/package.json'])['main']]
        suffixes = {'.js'}
    seen = set()
    while todo:
        label = todo.pop()
        require(isinstance(label,str) and re.fullmatch(r'(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*',label), 'referencia no local: '+str(label))
        if label in seen:
            continue
        require(label in ALLOW[area] or PurePosixPath(label).suffix in suffixes,'recurso no permitido: '+label)
        key = area+'/'+label
        require(key in files,'falta el recurso local: '+key)
        seen.add(label)
        refs = []
        if label.endswith('.html'):
            parser = HtmlAssets()
            parser.feed(files[key].decode('utf-8'))
            refs = parser.paths
        if area=='service' and label.endswith('.js'):
            names = re.findall(r'''\brequire\(\s*['"](\./[^'"]+)['"]\s*\)''',files[key].decode('utf-8'))
            refs = [n if n.endswith('.js') else n+'.js' for n in names]
        for ref in refs:
            require(not ref.startswith('/') and '\\' not in ref and '..' not in ref.split('/'), 'referencia insegura: '+ref)
            todo.append(str(PurePosixPath(label).parent/ref.removeprefix('./')))
    return seen


def snapshot(root):
    files = {}
    for area in ('app', 'service'):
        start = root/area
        plain(start, True)
        for base, dirs, names in os.walk(start, followlinks=False):
            dirs[:] = [d for d in dirs if d not in EXCLUDE]
            for d in dirs:
                plain(Path(base)/d, True)
            for name in names:
                if name.endswith(('.pyc','.test.js','.spec.js')) or name in ('.gitignore','.DS_Store'):
                    continue
                path = Path(base)/name
                rel = path.relative_to(start).as_posix()
                require(rel in ALLOW[area] or path.suffix in ({'.html','.css','.js','.png'} if area=='app' else {'.js'}),
                        'fuente no autorizada: ' + area + '/' + rel)
                files[area+'/'+rel] = source(path)
        listed = {k.split('/',1)[1] for k in files if k.startswith(area+'/')}
        extra = listed - reachable(area, files)
        require(not extra, 'fuente no autorizada/no referenciada: '+str(sorted(extra)))
    plain(root/'worker', True)
    worker = source(root/'worker/worker.py')
    tree = ast.parse(worker, feature_version=(3,8))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            deps = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or '']
            require(not getattr(node,'level',0) and all(n.split('.')[0] in sys.stdlib_module_names for n in deps), 'worker no autónomo: ' + repr(deps))
    require(any(isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'" for n in tree.body),
            'falta la entrada ejecutable del worker: __main__')
    files['worker/worker.py'] = worker
    return files


def meta(files):
    app = decode(files['app/appinfo.json'])
    svc = decode(files['service/services.json'])
    npm = decode(files['service/package.json'])
    version = app['version']
    require(app['id'] == APP and app['type'] == 'web' and re.fullmatch(r'\d+\.\d+\.\d+', version) and
            'app/'+app['main'] in files and 'app/'+app['icon'] in files, 'identidad/entrada UI incorrecta')
    require(svc['id'] == SERVICE and [s['name'] for s in svc['services']] == [SERVICE], 'registro de servicio distinto')
    require(npm['name'] == SERVICE and npm['version'] == version and 'service/'+npm['main'] in files, 'metadatos Node distintos')
    require(not npm.get('scripts') and not app.get('trustLevel') and not app.get('privileged') and
            not svc.get('executable'), 'privilegios/ejecutables/hooks fuera del contrato')
    return version


def companion(worker):
    template = source(HOME/'packaging/admin.py.in').replace(b'\r\n',b'\n')
    require(template.count(b'@WORKER_SHA@') == 1, 'plantilla de administración incorrecta')
    core = template.replace(b'@WORKER_SHA@', sha(worker).encode('ascii'))
    manager = core + b"\nif __name__ == '__main__':\n    manage()\n"
    call = '    install(%r, %r, %r)\n' % (base64.b64encode(manager), base64.b64encode(worker), sha(manager))
    installer = core + b"\nif __name__ == '__main__':\n" + call.encode('ascii')
    for script in (installer, manager):
        ast.parse(script, feature_version=(3,8))
    return {'worker.py':worker, 'manager.py':manager, 'provision.py':installer}


def payload(files):
    return {(AP + 'companion/worker.py' if name == 'worker/worker.py' else
             (AP if name.startswith('app/') else SP) + name.split('/',1)[1]): blob for name,blob in files.items()}


def ar(blob):
    require(blob.startswith(b'!<arch>\n') and len(blob)<=LIMIT, 'IPK/ar inválido')
    pos, parts = 8, {}
    while pos < len(blob):
        header = blob[pos:pos+60]
        require(len(header)==60 and header[-2:]==b'`\n', 'cabecera ar')
        name = header[:16].rstrip().removesuffix(b'/').decode('ascii')
        size = int(header[48:58].strip())
        pos += 60
        require(0 <= size <= len(blob)-pos and name not in parts, 'miembro ar inválido/repetido')
        parts[name] = blob[pos:pos+size]
        pos += size
        if size % 2:
            require(blob[pos:pos+1] == b'\n', 'padding ar')
            pos += 1
    require(set(parts) == {'control.tar.gz','data.tar.gz','debian-binary'} and parts['debian-binary']==b'2.0\n', 'miembros IPK inesperados')
    return parts


def tar(blob, permitted):
    dec = zlib.decompressobj(31)
    raw = dec.decompress(blob,LIMIT+1)
    require(dec.eof and not dec.unused_data and len(raw)<=LIMIT, 'gzip truncado/concatenado/excesivo')
    allowed_dirs = {str(parent) for n in permitted for parent in PurePosixPath(n).parents if str(parent) != '.'}
    entries, seen = {}, set()
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        for m in archive:
            name = m.name
            require(name not in seen and not m.pax_headers and not m.mode & 0o7000, 'miembro duplicado/atributos privilegiados: '+name)
            seen.add(name)
            if m.isdir():
                require(name in allowed_dirs, 'directorio extraño: '+name)
            else:
                require(m.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and name in permitted, 'miembro no autorizado: '+name)
                entries[name] = archive.extractfile(m).read()
        require(not any(raw[archive.offset:]), 'datos ocultos al final del tar')
    require(set(entries)==set(permitted), 'inventario incompleto: '+str(set(permitted)-set(entries)))
    return entries


def inspect(ipk, files):
    version = meta(files)
    pieces = ar(source(ipk))
    ctrl, = tar(pieces['control.tar.gz'],{'control'}).values()
    fields = unique([line.split(': ',1) for line in ctrl.decode('utf-8').splitlines()])
    require(set(fields) == set('Package Version Section Priority Architecture Installed-Size Maintainer Description webOS-Package-Format-Version webOS-Packager-Version'.split()) and
            fields['Package']==APP and fields['Architecture']=='all' and fields['Version']==version and fields['webOS-Package-Format-Version']=='2', 'metadatos control inesperados')
    expect = payload(files)
    found = tar(pieces['data.tar.gz'],set(expect)|{PK})
    require(fields['Installed-Size'] == str(sum(map(len, found.values()))), 'Installed-Size no corresponde a data.tar.gz')
    require(decode(found[PK])=={'id':APP,'app':APP,'version':version,'services':[SERVICE]}, 'packageinfo no corresponde')
    for name, blob in expect.items():
        require(found[name] == blob,'no coincide el contenido de '+name)
    return fingerprint(found), sha(ctrl)


def manifest(files, ipk, side):
    members, ctrl = inspect(ipk,files)
    return dict(schema=1,cli=CLI,version=meta(files),ipk=ipk.name,sha256=sha(source(ipk)),control_sha256=ctrl,
                sources=fingerprint(files),payload=members,companion=fingerprint(side))


def verify(root, out):
    files = snapshot(root)
    side = companion(files['worker/worker.py'])
    plain(out, True)
    plain(out/'companion', True)
    ipk = out/(APP+'_'+meta(files)+'_all.ipk')
    require({x.name for x in out.iterdir()}=={ipk.name,'companion','delivery.json'}, 'inventario de salida distinto')
    require({x.name for x in (out/'companion').iterdir()}==set(side), 'compañero incompleto/distinto')
    for name, blob in side.items():
        require(source(out/'companion'/name) == blob,'compañero distinto: '+name)
    record = manifest(files,ipk,side)
    require(decode(source(out/'delivery.json')) == record, 'registro no coincide')
    print('Verificado:',ipk.name,record['sha256'], '(%d archivos en data.tar.gz)' % len(record['payload']))


def build(root, out):
    files = snapshot(root)
    version = meta(files)
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())), 'salida no vacía; elija otra (sin sobrescritura)')
    side = companion(files['worker/worker.py'])
    npm = shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    require(npm, 'npm no se encuentra en PATH')
    with tempfile.TemporaryDirectory(prefix='gamepadmapper-build-') as tmp:
        stage = Path(tmp)
        for name, blob in files.items():
            dst = stage/('app/companion/worker.py' if name=='worker/worker.py' else name)
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(blob)
        target = stage/'output'
        target.mkdir()
        # cwd nuevo; solo argumentos constantes llegan al .cmd de Windows. Sin registro/red.
        cmd = [npm,'exec','--offline','--yes','--package='+CLI,'--','ares-package']
        environment = dict(os.environ, npm_config_offline='true', npm_config_update_notifier='false', npm_config_audit='false')
        ver = subprocess.check_output(cmd+['--version'],cwd=stage,env=environment,text=True)
        require(re.search(r'^Version: 3\.2\.6\s*$',ver,re.M),'versión CLI distinta')
        subprocess.run(cmd+['--no-minify','-o','output','app','service'],cwd=stage,env=environment,check=True)
        ipk = target/(APP+'_'+version+'_all.ipk')
        record = manifest(files,ipk,side)
        (target/'companion').mkdir()
        for name, blob in side.items():
            (target/'companion'/name).write_bytes(blob)
        (target/'delivery.json').write_text(json.dumps(record,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        verify(root,target)
        out.mkdir(parents=True,exist_ok=True)
        for src in target.iterdir():
            if src.is_dir():
                shutil.copytree(src,out/src.name)
            else:
                with (out/src.name).open('xb') as ofile:
                    ofile.write(src.read_bytes())
    verify(root,out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','verify'])
    parser.add_argument('--root',type=Path,default=HOME)
    parser.add_argument('--out',type=Path,default=HOME/'dist')
    args = parser.parse_args()
    try:
        (build if args.action=='build' else verify)(args.root.absolute(),args.out.absolute())
    except (OSError,ValueError,KeyError,subprocess.SubprocessError,tarfile.TarError,zlib.error) as e:
        parser.exit(1,'ERROR: %s\n' % e)


if __name__=='__main__':
    main()
