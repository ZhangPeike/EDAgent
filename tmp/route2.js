const job = await eda.pcb_Document.startAutoRouting({
  optimization: 'ULTRA_FAST',
  existingPrimitiveMode: 'KEEP',
  engineConfig: {
    layers: [ { id: 1, dir: 'V' }, { id: 2, dir: 'H' } ],
    classes: [
      { name: 'PWR', nets: ['+5V'], width: 32, priority: 20 },
      { name: 'SIG', nets: ['CC1','DW_OD','DW_OC'], width: 10, priority: 10 }
    ]
  }
});
return { jobId: job.jobId };
