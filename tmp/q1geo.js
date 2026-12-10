const g = await eda.lib_Symbol.getGeometry('f7fec7f640ff4c3b9c9f5855dd161880', '0819f05c4eef4c71ace90d822a990e87');
if (!g) return { miss: true };
return { bbox: g.bodyBBox || g.bbox, pins: g.pins.map(p=>({n:p.pinNumber,nm:p.pinName,x:p.x,y:p.y,side:p.side,len:p.length})) };
