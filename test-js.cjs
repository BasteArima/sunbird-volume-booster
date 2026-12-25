// node test-js.cjs [path to packaged JS]
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const script = fs.readFileSync(process.argv[2] || 'volume-booster.js','utf8');
async function run(failure) {
  let schema, unload, calls=[], notices=[], settings, ticks=0;
  const phoenix = {
    settings:{define(s) {
      schema=s;
      return settings=Object.fromEntries(Object.entries(s).map(([k,v])=>[k,v.default]));
    }},
    native: failure==='permission' ? undefined : {
      async load(url,hash){
        if(process.argv[2]) {
          assert.match(hash,/^[a-f0-9]{64}$/);
          assert.ok(url.endsWith('/'+hash+'.dll'));
        }
        if(failure) throw Error('sunbird_native_init returned '+failure);
        return 0;
      },
      call(id,name,arg) {
        assert.equal(id,0);
        calls.push([name,arg]);
        if(name==='vb_status') return ticks++ ? 'media=1':'media=0';
        if(name==='vb_clear_boosts') return 'ok';
      }
    },
    ui:{toast(s){notices.push(s)}}, log:{info(){},error(){}},
    sleep:async()=>{}, onUnload(fn){unload=fn}
  };
  await vm.runInNewContext(script,{phoenix});
  schema.showStatus.onPress();
  if (failure) {
    assert.equal(calls.length,0);
    assert.ok(notices.at(-1).includes(failure==='permission'?'permission':'disabled'));
  } else {
    assert.deepEqual(calls[0],['vb_set_config','1,5']);
    assert.equal(ticks,3);
    assert.ok(notices.at(-1).endsWith('media=1'));
    settings.multiplier=1.6;
    schema.multiplier.onChange();
    assert.deepEqual(calls.at(-1),['vb_set_config','1,1.5']);
    settings.enabled=false;
    schema.enabled.onChange();
    assert.deepEqual(calls.at(-1),['vb_set_config','0,1.5']);
    schema.clearSaved.onPress();
    assert.equal(calls.at(-1)[0],'vb_clear_boosts');
    unload();
    let n=calls.length;
    schema.enabled.onChange();
    assert.equal(calls.length,n);
  }
}
(async()=>{for(const scenario of [0,-3,-9,'permission']) await run(scenario);
console.log('PASS: config, late audio, status, errors, permission, reset, unload');})();
