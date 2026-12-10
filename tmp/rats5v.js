const rats = await eda.pcb_Document.getRatlines();
return (rats.items||[]).filter(r => ['+5V','GND'].includes(r.net)).map(r => ({ net: r.net, a: r.start, b: r.end, an: r.startId, bn: r.endId }));
