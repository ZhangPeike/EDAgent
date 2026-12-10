const s = await eda.pcb_Document.getAutoJobStatus('autoroute-4');
return { state: s.state, progress: s.progress };
