"""Read-only PipeWire topology. No device access, recording or parameter writes."""
import json,subprocess

def summarize(data,sink_name):
    nodes=[]
    for item in data:
        if item.get('type')!='PipeWire:Interface:Node':continue
        info=item.get('info',{});props=info.get('props',{})
        nodes.append({'id':item['id'],'serial':props.get('object.serial'),
            'name':props.get('node.name'),'application':props.get('application.name'),
            'class':props.get('media.class'),'state':info.get('state'),
            'channels':props.get('audio.channels'),'position':props.get('audio.position')})
    links=[]
    for item in data:
        if item.get('type')!='PipeWire:Interface:Link':continue
        info=item.get('info',{})
        links.append({key:info.get(key) for key in ('output-node-id','input-node-id','output-port-id','input-port-id','state')})
    ports=[]
    for item in data:
        if item.get('type')!='PipeWire:Interface:Port':continue
        info=item.get('info',{});props=info.get('props',{})
        ports.append({'id':item['id'],'node':props.get('node.id'),'channel':props.get('audio.channel'),'direction':info.get('direction')})
    targets={node['id'] for node in nodes if node['name']==sink_name}
    sources={link['output-node-id'] for link in links if link['input-node-id'] in targets and link['state']=='active'}
    return {'nodes':nodes,'ports':ports,'links':links,
            'direct_active_inputs':[node for node in nodes if node['id'] in sources]}

def snapshot(sink_name):
    run=subprocess.run(['pw-dump'],capture_output=True,text=True,timeout=5)
    if run.returncode:raise RuntimeError('PipeWire bağlantıları okunamadı: '+run.stderr.strip()[:200])
    return summarize(json.loads(run.stdout),sink_name)
