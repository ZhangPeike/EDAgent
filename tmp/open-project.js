const uuid = __CLI__.args.uuid;
const opened = await eda.dmt_Project.openProject(uuid);
const ready = await eda.dmt_Project.waitForReady(uuid, 60000);
const info = await eda.dmt_Project.getProjectInfo(uuid);
return { opened, ready, info };
