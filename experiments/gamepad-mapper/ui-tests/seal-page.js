'use strict';
// The packaged index.html is the editable source. HTML parsing normalizes CRLF to LF.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const entry=path.join(__dirname,'../app/index.html');
function block(html, tag) {
 const blocks=Array.from(html.matchAll(new RegExp('<'+tag+'>([\\s\\S]*?)</'+tag+'>','gi')));
 if(blocks.length!==1)throw Error('Se esperaba un único bloque '+tag);
 return blocks[0][1].replace(/\r\n?/g,'\n');
}
function sealed(html) {
 const hash=tag=>"'sha256-"+crypto.createHash('sha256').update(block(html,tag),'utf8').digest('base64')+"'";
 const csp="default-src 'none'; script-src "+hash('script')+"; style-src "+hash('style')+"; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";
 const meta=/(<meta http-equiv="Content-Security-Policy" content=")[^"]*(">)/;
 if(!meta.test(html))throw Error('Falta CSP');
 return html.replace(meta,(_m,b,e)=>b+csp+e);
}
if(require.main===module){const page=fs.readFileSync(entry,'utf8'),next=sealed(page);if(page!==next)fs.writeFileSync(entry,next);}
module.exports={block,sealed};
