"""Static HTML report (design §5.5 review package)."""
from __future__ import annotations

import html
from datetime import datetime, timezone


def _e(x) -> str:
    return html.escape(str(x), quote=True)


def _status_cn(status: str) -> str:
    return {"pass": "通过", "fail": "失败", "unverified": "未执行"}.get(status, status)


def render_report(title: str, verify: dict, board: dict, ledger: dict,
                  bom: list[dict], assumptions: list[dict],
                  rule_stats: dict | None = None,
                  ess: dict | None = None) -> str:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    checks = verify.get("checks") or []
    unverified = verify.get("unverified") or []
    findings = verify.get("findings") or []
    repairs = verify.get("repairs") or []
    metrics = verify.get("metrics") or {}
    rule_stats = rule_stats or {}

    check_rows = "\n".join(
        f"<tr><td>{_e(c['name'])}</td><td class='{_e(c['status'])}'>"
        f"{_e(_status_cn(c['status']))}</td><td>{_e('; '.join(map(str, c.get('details', []))))}</td></tr>"
        for c in checks)
    finding_rows = "\n".join(
        f"<tr><td>{_e(f.get('rule_id'))}</td><td>{_e(f.get('severity'))}</td>"
        f"<td>{_e(f.get('scope'))}</td><td>{_e(f.get('explanation'))}</td>"
        f"<td>{_e((f.get('evidence') or {}).get('level'))}</td></tr>"
        for f in findings) or "<tr><td colspan='5'>无</td></tr>"
    bom_rows = "\n".join(
        f"<tr><td>{_e(b['ref'])}</td><td>{_e(b['lcsc'])}</td><td>{_e(b['mpn'])}</td>"
        f"<td>{_e(b['qty'])}</td><td>{_e(b['price_cny'])}</td>"
        f"<td>{_e(b['price_source'])}</td></tr>" for b in bom)
    assumption_rows = "\n".join(
        f"<tr><td>{_e(a.get('id'))}</td><td>{_e(a.get('text'))}</td>"
        f"<td>{_e(a.get('impact'))}</td><td>{_e(a.get('needs_user'))}</td></tr>"
        for a in assumptions) or "<tr><td colspan='4'>无</td></tr>"
    locked_rows = "\n".join(
        f"<tr><td>{_e(c.get('id'))}</td><td>{_e(c.get('type'))}</td>"
        f"<td>{_e(c.get('value'))}</td></tr>"
        for c in (ledger.get("constraints") or []) if c.get("locked")) \
        or "<tr><td colspan='3'>无</td></tr>"
    repair_rows = "\n".join(
        f"<tr><td>{_e(r.get('kind'))}</td><td>{_e(r.get('round'))}</td></tr>"
        for r in repairs) or "<tr><td colspan='2'>无</td></tr>"
    unverified_rows = "\n".join(f"<li>{_e(u)}</li>" for u in unverified) \
        or "<li>无</li>"

    ess_html = ""
    if ess:
        sil = ess.get("silicon") or ess
        clock = sil.get("clock_tree") or {}
        sysclk = clock.get("sysclk") or {}
        buses = clock.get("buses") or {}
        clock_rows = "".join(
            f"<tr><td>{_e(k)}</td><td>{_e(v.get('hz'))}</td><td>{_e(v.get('prescaler'))}</td></tr>"
            for k, v in buses.items())
        pin_rows = "".join(
            f"<tr><td>{_e(p.get('mcu_pin'))}</td><td>{_e(p.get('pin_no'))}</td>"
            f"<td>{_e(p.get('signal'))}</td><td>{_e(p.get('mode'))}</td>"
            f"<td>{_e(p.get('net'))}</td></tr>"
            for p in (sil.get("pins") or []))
        dma_rows = "".join(
            f"<tr><td>{_e(d.get('peripheral'))}</td><td>{_e(d.get('stream'))}</td>"
            f"<td>{_e(d.get('direction'))}</td><td>{_e(d.get('priority'))}</td></tr>"
            for d in (sil.get("dma") or [])) or "<tr><td colspan='4'>无</td></tr>"
        irq_rows = "".join(
            f"<tr><td>{_e(i.get('name'))}</td><td>{_e(i.get('vector'))}</td>"
            f"<td>{_e(i.get('preempt'))}</td></tr>"
            for i in (sil.get("irq") or []))
        build = ess.get("build") or {}
        static = ess.get("static") or {}
        test = ess.get("test") or {}
        mig = ess.get("migration") or {}
        mig_rows = "".join(
            f"<tr><td>{_e(d.get('category'))}</td><td>{_e(d.get('item'))}</td>"
            f"<td>{_e(d.get('before'))}</td><td>{_e(d.get('after'))}</td>"
            f"<td>{_e(d.get('action'))}</td><td>{_e(d.get('note'))}</td></tr>"
            for d in (mig.get("diff") or []))
        manual_rows = "".join(
            f"<tr><td>{_e(u.get('item'))}</td><td>{_e(u.get('reason'))}</td></tr>"
            for u in (mig.get("unsupported") or [])) or "<tr><td colspan='2'>无</td></tr>"
        ess_html = f"""
<h2>固件（ESS）时钟树</h2>
<p>MCU：{_e(sil.get('mcu', {}).get('part'))}　SYSCLK：{_e(sysclk.get('hz'))} Hz
（{_e(sysclk.get('source'))}）　Flash 等待：{_e(clock.get('flash_wait_states'))}</p>
<table><tr><th>总线</th><th>频率 (Hz)</th><th>预分频</th></tr>{clock_rows}</table>
<h2>引脚映射与网表交叉核对</h2>
<table><tr><th>MCU 引脚</th><th>引脚号</th><th>信号</th><th>模式</th><th>网络</th></tr>{pin_rows}</table>
<h2>DMA / 中断</h2>
<table><tr><th>外设</th><th>流/通道</th><th>方向</th><th>优先级</th></tr>{dma_rows}</table>
<table><tr><th>中断</th><th>向量</th><th>抢占优先级</th></tr>{irq_rows}</table>
<h2>构建 / 静态检查 / 仿真</h2>
<p>构建：{_e(build.get('status'))}　静态检查：{_e(static.get('status'))}
（error {_e(static.get('errors'))} / warning {_e(static.get('warnings'))}）
仿真：{_e(test.get('status'))}（backend {_e(test.get('backend'))}）</p>
<h2>迁移影响面</h2>
<table><tr><th>类别</th><th>项</th><th>变更前</th><th>变更后</th><th>动作</th><th>备注</th></tr>{mig_rows}</table>
<h2>人工迁移清单</h2>
<table><tr><th>项</th><th>原因</th></tr>{manual_rows}</table>
<p class="unverified">诚实边界：生成固件为骨架+示例业务逻辑，非量产；实时性以实板测量为准；
仿真机器不等于实芯片；不承诺安全认证。</p>
"""

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{_e(title)} · hwagent 评审包</title>
<style>
body{{font-family:system-ui,-apple-system,"PingFang SC",sans-serif;margin:2rem;color:#111}}
h1{{font-size:1.5rem}} h2{{margin-top:2rem;border-bottom:1px solid #ddd}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0}}
th,td{{border:1px solid #ddd;padding:.35rem .5rem;text-align:left;vertical-align:top}}
th{{background:#f5f5f5}} .pass{{color:#0a7a2f;font-weight:600}}
.fail{{color:#b00020;font-weight:600}} .unverified{{color:#8a6d00}}
code{{background:#f5f5f5;padding:.1rem .25rem}}
</style></head><body>
<h1>{_e(title)}</h1>
<p>生成时间：{_e(now)}　状态：<b class="{'pass' if verify.get('passed') else 'fail'}">
{'通过' if verify.get('passed') else '未通过'}</b>　完整度：
{'全部执行' if verify.get('complete') else '存在未执行项'}</p>
<h2>验证结果矩阵</h2>
<table><tr><th>检查项</th><th>状态</th><th>详情</th></tr>{check_rows}</table>
<h2>未验证项</h2><ul>{unverified_rows}</ul>
<p class="unverified">本切片不驱动嘉立创EDA；ERC/DRC/DFM 与制造文件导出由 Slice 2B 执行。</p>
<h2>接口规则发现</h2>
<table><tr><th>规则</th><th>级别</th><th>范围</th><th>说明</th><th>证据等级</th></tr>{finding_rows}</table>
<h2>修复记录</h2>
<table><tr><th>修复</th><th>轮次</th></tr>{repair_rows}</table>
<h2>假设清单</h2>
<table><tr><th>ID</th><th>假设</th><th>影响</th><th>需用户确认</th></tr>{assumption_rows}</table>
<h2>锁定约束</h2>
<table><tr><th>ID</th><th>类型</th><th>值</th></tr>{locked_rows}</table>
<h2>BOM（{len(bom)} 项）</h2>
<table><tr><th>位号</th><th>LCSC</th><th>型号</th><th>数量</th><th>单价</th><th>价格来源</th></tr>{bom_rows}</table>
<p>成本合计：{_e(metrics.get('cost_cny', '未知'))} 元；板面积：
{_e(metrics.get('area_mm2', '未知'))} mm²；规则统计：{_e(rule_stats)}</p>
{ess_html}
<h2>已知限制</h2>
<ul>
<li>价格来源为 estimate 的料号为估算值，下单前需在线复核。</li>
<li>本报告不替代 ERC/DRC/DFM；未执行项不得视为通过。</li>
<li>{'生成固件为骨架+示例业务逻辑，非量产；详见上方 ESS 段。' if ess else '生成固件/行业模板不在本切片范围。'}</li>
</ul>
</body></html>
"""
