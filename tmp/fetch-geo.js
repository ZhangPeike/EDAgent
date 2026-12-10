const out = {};
const items = {};
items["U1"] = { sym: "5d9bc63b55f748ce9b468230ae3d5362", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["U2"] = { sym: "104c3916953c4ea4ac42efc1acd9d060", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["U3"] = { sym: "0f0206680d6c4283af7f6e37f4447cf5", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["U4"] = { sym: "cf982bbf0b5e46afa9f895e112c1f505", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["J1"] = { sym: "8de51be61d8845edaaae6c1109a76c83", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["SW1"] = { sym: "d727cd010143468ba159cda3b6387681", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["D1"] = { sym: "1bbe5b80e3d4445ab6f73fb19e52d9ca", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R1"] = { sym: "e3120a86101641efbd9b491cf542c3e7", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R3"] = { sym: "bc2ebaa05fb04df88e0b7758aa171350", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R4"] = { sym: "870c20b2600447928f44bf1107654615", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R5"] = { sym: "8ed82048dc84412798b56ff49aafe386", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R6"] = { sym: "375a36b4151e4dc8933f68be3bf806b7", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R7"] = { sym: "be57362bc72c4d18bba90a54bab1a61d", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["R8"] = { sym: "17bb9f22fb2346a09ccbd1f8e62d1bb1", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["C1"] = { sym: "7bcb5802b778444b92151f1edf5b54b7", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["C3"] = { sym: "e53814f983134f318181ba5b8486424a", lib: "0819f05c4eef4c71ace90d822a990e87" };
items["D2"] = { sym: "1b3e89716e5145c98be4396e6fe996ea", lib: "0819f05c4eef4c71ace90d822a990e87" };
// Q1: searchByProperties 精查 C20917
try {
  const q = await eda.lib_Device.searchByProperties({ supplierId: "C20917" }, undefined, undefined, undefined, 5, 1);
  const hit = (q||[]).find(d => d.symbol);
  if (hit) items.Q1 = { sym: hit.symbol.uuid, lib: hit.symbol.libraryUuid };
} catch (e) { out.Q1err = e.message.slice(0,120); }
for (const [k, v] of Object.entries(items)) {
  try {
    const g = await eda.lib_Symbol.getGeometry(v.sym, v.lib);
    out[k] = g ? { bbox: g.bodyBBox || g.bbox, pins: g.pins, texts: g.texts } : undefined;
  } catch (e) { out[k] = { error: e.message.slice(0,150) }; }
}
return out;