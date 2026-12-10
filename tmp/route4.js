const result = await eda.pcb_Document.autoRouting();
return { success: result.success, ok: result.successNetsCount, total: result.totalNetsCount, failed: result.failedNets, ms: result.duration };
