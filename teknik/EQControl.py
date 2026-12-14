"""Mutate only the PID/name/serial-verified owned filter's control parameters."""
import json,math,subprocess,time
import UserEQ
import MusicEQ
def run(command):
    result=subprocess.run(command,capture_output=True,text=True,timeout=5)
    if result.returncode:raise RuntimeError('EQ komutu uygulanamadı: '+result.stderr.strip()[:300])
    return result.stdout
def snapshot():return json.loads(run(['pw-dump']))
def owned_node(data,name,pid,identity=None):
    rows=[n for n in data if n.get('type')=='PipeWire:Interface:Node' and n.get('info',{}).get('props',{}).get('node.name')==name]
    if len(rows)!=1:raise RuntimeError('Uygulamanın EQ bağlantısı tekil değil veya henüz hazır değil.')
    node=rows[0];props=node['info']['props']
    # Native pw-dump puts process identity on Client, not usually on Node.
    clients=[c for c in data if c.get('id')==props.get('client.id') and c.get('type')=='PipeWire:Interface:Client']
    if len(clients)!=1:raise RuntimeError('EQ bağlantısının sahibi okunamadı; ayar gönderilmedi.')
    owner=clients[0].get('info',{}).get('props',{})
    owner_pid=owner.get('pipewire.sec.pid',owner.get('application.process.id'))
    if str(owner_pid)!=str(pid) or props.get('media.class')!='Audio/Sink':raise RuntimeError('EQ bağlantısının süreç kimliği uyuşmuyor; ayar gönderilmedi.')
    if props.get('application.process.id') is not None and str(props['application.process.id'])!=str(pid):raise RuntimeError('EQ düğümü ve istemci kimliği uyuşmuyor.')
    serial=props.get('object.serial')
    if serial is None:raise RuntimeError('EQ bağlantı kimliği okunamadı.')
    if identity is not None and (node['id'],str(serial))!=identity:raise RuntimeError('EQ bağlantısı değişti; eski ayar komutu gönderilmedi.')
    return node
def parameters(node):
    result={}
    for item in node.get('info',{}).get('params',{}).get('Props',[]):
        values=item.get('params',{})
        if isinstance(values,dict):result.update(values)
        elif isinstance(values,list) and len(values)%2==0:
            result.update(zip(values[::2],values[1::2]))
    return result
def matches(node,wanted):
    actual=parameters(node)
    return all(k in actual and isinstance(actual[k],(int,float)) and math.isfinite(actual[k]) and abs(actual[k]-v)<1e-4 for k,v in wanted.items())
def apply(name,pid,value,processing="classic"):
    wanted=(MusicEQ.controls if processing=="music" else UserEQ.controls)(value);node=owned_node(snapshot(),name,pid)
    identity=(node['id'],str(node['info']['props']['object.serial']))
    # Confirm controls exist before any mutation. Reject foreign or older graphs.
    if not set(wanted)<=set(parameters(node)):raise RuntimeError('Çalışan sürüm kullanıcı EQ denetimlerini sunmuyor.')
    # Re-resolve immediately before sending, checking object.serial against ID reuse.
    owned_node(snapshot(),name,pid,identity)
    if not matches(node,wanted):
        flat=[v for pair in wanted.items() for v in pair]
        run(['pw-cli','set-param',str(identity[0]),'Props',json.dumps({'params':flat},allow_nan=False)])
    deadline=time.monotonic()+3
    while True:
        node=owned_node(snapshot(),name,pid,identity)
        if matches(node,wanted):return {'node_id':identity[0],'object_serial':identity[1],'controls':wanted,'verified':True}
        if time.monotonic()>=deadline:raise RuntimeError('EQ değişikliğinin yanıtı doğrulanamadı; bağlantı günlüğü korundu.')
        time.sleep(.1)
