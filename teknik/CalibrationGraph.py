#!/usr/bin/env python3
"""Temporary fixed-calibration PipeWire graph. Does not install or select defaults."""
from pathlib import Path
import json
from LabAudio import ROOT,readj
SINK='blackshark.calibration.check'
OUTPUT=SINK+'.output'
DESCRIPTION='Ozix Spatial Audio Calibration Test'
POSITIONS=['FL','FR','FC','LFE','RL','RR','SL','SR']
CHANNEL_MAP='front-left,front-right,front-center,lfe,rear-left,rear-right,side-left,side-right'

def config(target):
    package=readj(ROOT/'package.json');gain=package['fixed_output_gain'];nodes=[];links=[];inputs=[]
    contract=readj(ROOT/'model/channel-contract.json')
    for i,row in enumerate(contract['channels_by_index']):
        if row['index']!=i or row['pipewire_position']!=POSITIONS[i]:raise ValueError('Channel contract mismatch')
        name='source'+str(i);nodes.append({'type':'builtin','name':name,'label':'copy'});inputs.append(name+':In')
        for ear in range(2):
            conv=name+'_ear'+str(ear)
            nodes.append({'type':'builtin','name':conv,'label':'convolver','config':{'filename':str(ROOT/'model'/row['ir_file']),'channel':ear,'gain':gain,'blocksize':256,'tailsize':2048}})
            links.extend([{'output':name+':Out','input':conv+':In'},{'output':conv+':Out','input':('mixL' if ear==0 else 'mixR')+':In '+str(i+1)}])
    for ear in ['L','R']:nodes.append({'type':'builtin','name':'mix'+ear,'label':'mixer','control':{'Gain '+str(i+1):1. for i in range(8)}})
    module={'name':'libpipewire-module-filter-chain','args':{'node.description':DESCRIPTION,'media.name':DESCRIPTION,'filter.graph':{'nodes':nodes,'links':links,'inputs':inputs,'outputs':['mixL:Out','mixR:Out']},'capture.props':{'node.name':SINK,'node.description':DESCRIPTION,'media.class':'Audio/Sink','node.virtual':True,'priority.session':1,'audio.rate':48000,'audio.channels':8,'audio.position':POSITIONS,'channelmix.upmix':False},'playback.props':{'node.name':OUTPUT,'target.object':target,'node.dont-fallback':True,'node.passive':True,'audio.rate':48000,'audio.channels':2,'audio.position':['FL','FR'],'stream.dont-remix':True}}}
    modules=[{'name':'libpipewire-module-rt','flags':['ifexists','nofail']},{'name':'libpipewire-module-protocol-native'},{'name':'libpipewire-module-client-node'},{'name':'libpipewire-module-adapter'},module]
    return 'context.properties = { log.level = 2 }\ncontext.spa-libs = { audio.convert.* = audioconvert/libspa-audioconvert support.* = support/libspa-support }\ncontext.modules = '+json.dumps(modules,indent=2)+'\n'
