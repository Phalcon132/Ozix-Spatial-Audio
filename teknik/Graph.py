#!/usr/bin/env python3
"""FIR/EQ graph, independent output gain, and linked stereo sample protection."""
import json
import UserEQ
import MusicEQ
import OutputGuard
from CalibrationGraph import config as calibration_config, POSITIONS, CHANNEL_MAP
SINK='blackshark.spatial.app'
OUTPUT=SINK+'.output'
DESCRIPTION='Ozix Spatial Audio'

def config(target,settings=None,processing="classic"):
    if processing not in {"classic","music"}:raise ValueError("Unknown processing mode")
    original=calibration_config(target)
    prefix,encoded=original.split('context.modules = ',1)
    modules=json.loads(encoded)
    args=modules[-1]['args']
    args['node.description']=args['media.name']=DESCRIPTION
    args['capture.props'].update({'node.name':SINK,'node.description':DESCRIPTION})
    args['playback.props']['node.name']=OUTPUT
    # Keep the stream alive without a target during a USB mode change. Only the
    # owned output's explicit target metadata is moved; no default is changed.
    args['playback.props'].update({'node.dont-move':False,'node.dont-reconnect':False,
                                   'node.dont-fallback':True,'node.linger':True})
    graph=args['filter.graph']
    setting=UserEQ.defaults() if settings is None else UserEQ.validate(settings)
    controls=(MusicEQ.controls if processing=="music" else UserEQ.controls)(setting)
    # Only the FC input gets the documented new-minus-old +4 dB calibration.
    # Keep both ear FIRs, source order and all other source paths unchanged.
    center=next(node for node in graph['nodes'] if node['name']=='source2')
    center.update(label='mixer',control={'Gain 1':controls['source2:Gain 1']})
    graph['inputs'][2]='source2:In 1'
    signals=[]
    for ear in ['L','R']:
        pre='eqPre'+ear
        graph['nodes'].append({'type':'builtin','name':pre,'label':'mixer','control':{'Gain 1':controls[pre+':Gain 1']}})
        graph['links'].append({'output':'mix'+ear+':Out','input':pre+':In 1'})
        previous=pre
        for i,hz in enumerate(MusicEQ.FREQUENCIES if processing=="music" else UserEQ.FREQUENCIES):
            name='eq'+ear+str(i)
            graph['nodes'].append({'type':'builtin','name':name,'label':'bq_peaking','control':{'Freq':hz,'Q':MusicEQ.quality(hz) if processing=='music' else UserEQ.Q,'Gain':controls[name+':Gain']}})
            graph['links'].append({'output':previous+':Out','input':name+':In'})
            previous=name
        output='output'+ear
        graph['nodes'].append({'type':'builtin','name':output,'label':'mixer','control':{'Gain 1':controls[output+':Gain 1']}})
        if processing=='classic':
            graph['links'].append({'output':previous+':Out','input':output+':In 1'})
        signals.append(previous+':Out' if processing=='music' else output+':Out')
    OutputGuard.append(graph,signals,processing)
    if processing=='music':
        for ear,signal in zip(['L','R'],list(graph['outputs'])):
            graph['links'].append({'output':signal,'input':'output'+ear+':In 1'})
        graph['outputs']=['outputL:Out','outputR:Out']
    return prefix+'context.modules = '+json.dumps(modules,indent=2)+'\n'
