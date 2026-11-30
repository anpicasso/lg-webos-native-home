const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
// Exercise the committed delta text on synthetic LaunchPoints, without LG firmware.
// Set LG_GENERATED_HOME to the private builder output to also test unchanged LG call sites.
const fullDir = process.env.LG_GENERATED_HOME;
const spec = require('../deltas.json');
const source = name => {
    const output = `native-${name}.qml`;
    if (fullDir) return fs.readFileSync(path.join(fullDir, output), 'utf8');
    return spec.files.find(e => e.output === output).edits.map(h => h.lines.join('')).join('\n');
};
const fullTest = (name, fn) => test(name, {skip: fullDir ? false : 'requires private reconstructed QML'}, fn);
const ribbon = source('MainRibbon'), view = source('MainView');
// Run bodies straight from the staged components; only Qt objects/signals are simulated.
function block(s, marker) {
    const a = s.indexOf(marker);
    assert.notEqual(a, -1, marker);
    let i = s.indexOf('{', a), level = 1;
    while (++i < s.length && level) level += (s[i] === '{') - (s[i] === '}');
    assert.equal(level, 0, marker);
    return s.slice(a, i);
}
function load(s, names, env = {}) {
    const ctx = vm.createContext(env);
    for (const name of names) vm.runInContext(block(s, `function ${name}(`), ctx);
    return ctx;
}
const hidden = ['com.webos.app.homeconnect', 'com.webos.app.roomconnect', 'amazon.alexa.view',
    'org.webosbrew.safeupdate', 'org.webosbrew.bridge-64to32', 'com.webos.app.lgchannels', 'com.webos.app.sportsteamsettings'];
function apps(n) { return Array.from({length:n}, (_,i)=>({id:'app'+i,title:'Tile '+(100-i),launchPointId:'point'+i})); }
function fixture(n) {
    const a = apps(n);
    if(n) a[0].id = 'com.webos.app.browser';
    if(n > 1) a[n-1].id = 'netflix';
    const entries = [null, {title:'missing id'}];
    a.forEach((o,i) => { if(i<hidden.length) entries.push({id:hidden[i]}); entries.push(o); });
    return {entries,a};
}
test('native projection, no sentinel: 0/1/6/12/13/32, sparse and filtered', () => {
    const {categoryLayout} = load(ribbon,['categoryLayout']);
    for(const n of [0,1,6,12,13,32]) {
        const {entries,a} = fixture(n);
        const snapshot = JSON.stringify(entries);
        for(const expanded of [false,true]) {
            const g = categoryLayout(entries,expanded), expected = expanded ? a : a.slice(0,12);
            assert.deepEqual(Array.from(g.order,i=>entries[i]),expected);
            assert.equal(g.catalogCount,n); assert.equal(g.rows,Math.ceil(expected.length/6));
            g.order.forEach((i,k)=>assert.deepEqual([g.slots[i].row,g.slots[i].col],[Math.floor(k/6),k%6]));
            entries.forEach((o,i)=>assert.equal(!!g.slots[i],expected.includes(o)));
        }
        assert.equal(JSON.stringify(entries),snapshot);
    }
});

function home(n) {
    const {entries,a} = fixture(n);
    const model = {get:i=>({entry:entries[i]}),get count(){return entries.length;}};
    let focus = 'grid';
    const root = {gridMode:true,activeFocus:true, visible:true,allAppsExpanded:false, selectedLaunchPointId:'', getItemX(){}};
    const mainList = {model,currentIndex:entries.indexOf(a[0]),get count(){return entries.length;}};
    const appGrid = {currentIndex:mainList.currentIndex, firstRow:0, pageRows:3, contentY:0,originY:0,contentHeight:812,height:812,cellHeight:260,activeFocus:true,
        currentItem:{forceActiveFocus(){focus='tile';}}, forceActiveFocus(){focus='grid';},
        positionViewAtIndex(){}, cancelFlick(){}, positionViewAtBeginning(){this.firstRow=0;}};
    const uiController = {isRecentMode:false,isEditMode:false,mainView:{focusSidebar(){focus='rail';},focusSidebarSearch(){focus='search';}}};
    const names = ['categoryLayout','categorySelectionIndex','refreshCategoryLayout','setAllAppsExpanded','categoryTargetIndex','navigateGrid','focusCurrentGridItem','restoreGridFocus'];
    // Additional functions, when present, are real production helpers too.
    for(const name of ['gridWheelPosition','containGridRow']) if(ribbon.includes('function '+name+'(')) names.push(name);
    const ctx = load(ribbon,names,{root,mainList,appGrid,uiController,systemProperties:{isRTLLocale:false}, rootWindow:{active:true},GridView:{Contain:1},Qt:{callLater:f=>f()},gridEditButton:{forceActiveFocus(){focus='edit';}},gridBackButton:{forceActiveFocus(){focus='obsolete-back';}}});
    for(const name of names) root[name] = ctx[name];
    root.categoryGeometry = root.categoryLayout([],false); root.refreshCategoryLayout();
    return {root,ctx,uiController,mainList,appGrid,entries,a,focus:()=>focus,
        at(k){const i=entries.indexOf(a[k]);appGrid.currentIndex=i;mainList.currentIndex=i;root.selectedLaunchPointId=a[k].launchPointId;},
        selected(){return entries[appGrid.currentIndex];}, key(d){return root.navigateGrid(d);}};
}
test('DOWN from each second-row column expands to same column or nearest real app',()=>{
    for(const n of [12,13,16,18,32]) for(let col=0;col<6;col++) {
        const h=home(n);h.at(6+col);assert.equal(h.key('down'),true);
        assert.equal(h.root.allAppsExpanded,n>12);assert.equal(h.selected(),h.a[n===12?6+col:Math.min(12+col,n-1)]);
    }
});
test('UP collapses from expanded first row; Back maps deep selection to visible app in column',()=>{
    const h=home(32);h.at(9);h.key('down');h.key('up');h.key('up');h.key('up');
    assert.equal(h.root.allAppsExpanded,false);assert.equal(h.selected(),h.a[3]);
    for(const pos of [0,7,16,23,30,31]) {
        h.at(6); h.key('down'); h.at(pos); h.root.setAllAppsExpanded(false);
        assert.equal(h.root.allAppsExpanded,false);assert.equal(h.selected(),h.a[pos<12?pos:6+pos%6]);
    }
});
test('same launch point follows a native editor reorder past compact limit and later sparse model move',()=>{
    const h=home(32);h.at(4); const selected=h.selected();
    h.root.gridMode=false;h.entries.splice(h.entries.indexOf(selected),1);h.entries.push(selected);h.root.refreshCategoryLayout();
    h.mainList.currentIndex=0;h.root.gridMode=true;h.root.restoreGridFocus();
    assert.equal(h.root.allAppsExpanded,true);assert.equal(h.selected(),selected);assert.equal(h.focus(),'tile');
    h.entries.splice(h.entries.indexOf(selected),1);h.entries.unshift(selected);h.root.refreshCategoryLayout();
    assert.equal(h.selected(),selected); assert.equal(h.appGrid.currentIndex,0);
    assert.equal(h.root.categoryGeometry.order[0],0);
});
test('compact first-row Up follows visual columns: 1-2 Search, 3-6 Edit',()=>{
    for (let c=0;c<6;c++) {const h=home(20); h.at(c); assert.equal(h.key('up'),true); assert.equal(h.focus(),c<2?'search':'edit','column '+(c+1));}
});
test('rail and native editor remain reachable, Recents does not take grid input',()=>{
    const h=home(18);h.at(0);h.key('left');assert.equal(h.focus(),'rail');h.key('up');assert.equal(h.focus(),'search');
    h.at(5);h.key('up');assert.equal(h.focus(),'edit');h.at(11);h.key('right');assert.equal(h.focus(),'edit');
    h.uiController.isRecentMode=true;assert.equal(h.key('down'),false);assert.equal(h.root.allAppsExpanded,false);
    const empty=home(0);empty.key('up');assert.equal(empty.focus(),'edit');
});

test('expanded page keeps every fitting whole row; overflow scrolls one row, never half a tile',()=>{
    const {rowsThatFit,containGridRow,gridWindow}=load(ribbon,['rowsThatFit','containGridRow','gridWindow']);
    for (const scale of [1,2/3]) for (const [h,want] of [[260,1],[535,1],[536,2],[812,3],[910,3],[1088,4]])
        assert.equal(rowsThatFit(h*scale,260*scale,276*scale),want);
    for(const [count,capacity] of [[0,3],[12,3],[13,3],[24,4],[25,4],[32,3],[49,4]]){
        let rows=Math.ceil(count/6),top=0;
        for(let row=0;row<rows;row++) {
            let next=containGridRow(top,row,capacity,rows);assert.ok(next-top===0||next-top===1);top=next;
            let w=gridWindow(rows,capacity,top,count,true);
            assert.equal(w.scrollbar,rows>capacity);assert.equal(w.moreBelow,row<rows-1&&top+capacity<rows);
            assert.ok(top<=row&&row<top+capacity);
        }
        for(let row=rows-1;row>=0;row--){let next=containGridRow(top,row,capacity,rows);assert.ok(top-next===0||top-next===1);top=next;}
        assert.equal(top,0);
        const w=gridWindow(Math.min(2,rows),2,0,count,false);assert.equal(w.moreBelow,count>12);assert.equal(w.scrollbar,false);
    }
});
test('release of native Back/Exit collapses any expanded row only; compact, Recents, editor and other keys pass',()=>{
    const body=block(view,'Keys.onReleased:').replace('Keys.onReleased:', '');
    for(const mode of ['expanded','compact','editor','recents']) for(const key of [412,500,99]) {
        const h=home(37);h.at(9);h.key('down');h.at(34); if(mode==='compact')h.root.setAllAppsExpanded(false);
        h.uiController.isEditMode=mode==='editor';h.uiController.isRecentMode=mode==='recents';
        const event={key,accepted:true};const ctx={root:{main:h.root,nativeGridEnabled:mode!=='editor',nativeAppsExpanded:h.root.allAppsExpanded},uiController:h.uiController,event,webOS:{Key_webOS_Back:412,Key_webOS_Exit:500}};
        vm.runInNewContext(body,ctx);const handled=mode==='expanded'&&key!==99;
        assert.equal(event.accepted,handled);assert.equal(h.root.allAppsExpanded,!(handled||mode==='compact'));
    }
});
fullTest('compact and expanded move between the original shelf positions and full viewport, including intermediate frame',()=>{
    for(const progress of [0,.25,.5,1]) {
        const env={root:{nativeGridEnabled:true,nativeGridProgress:progress,nativeExpandedAreaHeight:954,height:1080,main:{preferredHeight:580},nativeInputsHeight:0,nativeInputsGap:0},styleSheet:{getRValue:n=>n}};
        const c=load(view,['getHomeAppListAreaYPosition','nativeAppAreaHeight','getGridAppAreaHeight'],env);
        assert.equal(c.getHomeAppListAreaYPosition(),400-310*progress);
        assert.equal(c.getGridAppAreaHeight(),580+(954-580)*progress);
    }
});
test('presentation has no catalog/back buttons; edit is selectable and decorative controls cannot get focus',()=>{
    assert.doesNotMatch(ribbon,/nativeAllAppsCard|nativeAllAppsBack|Todas las apps|text: "Volver"/);
    const edit=block(ribbon,'Selectable {\n        id: gridEditButton');assert.match(edit,/Editar apps/);assert.match(edit,/doLaunch\(systemProperties.editLaunchPoint\)/);
    const chevron=block(ribbon,'Item {\n        id: gridDownHint');assert.doesNotMatch(chevron,/MouseArea|Keys\.|Selectable/);assert.match(chevron,/appGrid.rowWindow.moreBelow/);
    assert.match(ribbon,/objectName: "nativeAppScrollIndicator"[\s\S]{0,1200}appGrid.rowWindow.scrollbar/);
    const landscape=block(view.slice(view.indexOf('color: root.nativeGridEnabled ? "#11171D"')),'Image {');assert.doesNotMatch(landscape,/!root.nativeAppsExpanded/);
    assert.match(view,/Behavior on nativeGridProgress/);
});

fullTest('native Home reset after a deep row reopens on first real compact tile',()=>{
    const h=home(35);h.at(8);h.key('down');h.at(32);h.mainList.positionViewAtBeginning=()=>{};
    load(ribbon,['reset'],h.ctx).reset();assert.equal(h.root.allAppsExpanded,false);
    assert.equal(h.selected(),h.a[0]);assert.equal(h.root.categoryGeometry.order.length,12);
});
fullTest('editor focus tracks the actual native delegate rather than an old numeric index',()=>{
    const h=home(21);h.at(4);h.root.gridMode=false;h.uiController.isEditMode=true;
    const obj=h.a[18];const i=h.entries.indexOf(obj);
    const editor=ribbon.slice(ribbon.indexOf('id: editableArea'),ribbon.indexOf('id: closeButtonLoader'));
    const start=editor.indexOf('//Audio guidance');const b=block(editor.slice(start),'onActiveFocusChanged:').replace('onActiveFocusChanged:','');
    Object.assign(h.ctx,{objData:obj,index:i,activeFocus:true,launchPoint:{forceActiveFocus(){}},getItemX(){},mainList:h.mainList});
    vm.runInContext(b,h.ctx);assert.equal(h.root.selectedLaunchPointId,obj.launchPointId);
    h.entries.splice(i,1);h.entries.splice(1,0,obj);h.uiController.isEditMode=false;h.root.gridMode=true;h.root.restoreGridFocus();
    assert.equal(h.selected(),obj);assert.equal(h.root.categoryGeometry.order[0],1);
});
test('real containment and wheel use integral rows without losing selected native object',()=>{
    const h=home(32);h.at(11);h.key('down');h.appGrid.pageRows=3;
    const c=load(ribbon,['gridWindow','scrollGrid','containGridRow','positionViewAtIndex'],h.ctx);
    Object.defineProperty(h.root,'gridRows',{get:()=>h.root.categoryGeometry.rows});
    Object.defineProperty(h.appGrid,'rowWindow',{get:()=>c.gridWindow(h.root.gridRows,3,h.appGrid.firstRow,32,h.root.allAppsExpanded)});
    // positionViewAtIndex is a method of the appGrid QML scope.
    Object.defineProperties(c,{rowWindow:{get:()=>h.appGrid.rowWindow},pageRows:{get:()=>3},firstRow:{get:()=>h.appGrid.firstRow,set:v=>h.appGrid.firstRow=v}});
    h.appGrid.positionViewAtIndex=c.positionViewAtIndex;
    for(const [pos,top] of [[17,0],[23,1],[29,2],[31,3],[25,3],[19,3],[13,2],[7,1],[1,0]]){
        h.at(pos);c.positionViewAtIndex(h.appGrid.currentIndex,0);assert.equal(h.appGrid.firstRow,top);
    }
    const before=h.selected();for(const [delta,row] of [[-1,1],[-120,2],[-480,3],[-120,3],[1,2],[480,1],[120,0],[120,0]]){
        c.scrollGrid(delta);assert.equal(h.appGrid.firstRow,row);assert.equal(h.selected(),before);
    }
});
