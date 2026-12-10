// 创建工程（半离线 → EPRJ3 文件夹格式）
const uuid = await eda.dmt_Project.createProject(
  '555呼吸灯板-锂电TypeC充电',
  '555-breathing-led',
  undefined,
  undefined,
  '555 breathing LED, 1S Li-Po 500mAh, Type-C 500mA charge (TP4056+DW01+FS8205A), dia45mm keychain'
);
if (!uuid) throw new Error('createProject returned undefined');
const ready = await eda.dmt_Project.waitForReady(uuid, 60000);
// 回读工程信息
const info = await eda.dmt_Project.getProjectInfo(uuid);
// 工程根路径
const roots = await eda.sys_FileSystem.getProjectsPaths();
return { uuid, ready, info, roots };
