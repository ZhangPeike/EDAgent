const job = await eda.pcb_Document.startAutoRouting({
  optimization: 'ULTRA_FAST',
  existingPrimitiveMode: 'REMOVE',
  engineConfig: {
    layers: [ { id: 1, dir: 'V' }, { id: 2, dir: 'H' } ],
    classes: [
      { name: 'PWR', nets: ['+5V', 'BATT', 'BAT_N', 'SYS'], width: 32, priority: 20 },
      { name: 'SIG', nets: ['CC1','CC2','PROG','DW_VCC','DW_OD','DW_OC','DIS','CAP','CONT','Q1S','LED_K','D1A','D2A'], width: 10, priority: 10 }
    ]
  }
});
return { jobId: job.jobId };
