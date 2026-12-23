# 给 D 的本机库接入约定（issue 15）

GET /api/status 增加 libraryVersion: 1，workflowVersion 仍为 4。缺少能力时提示更新服务，保留当前下载。以下写操作为同源 POST JSON，成功均为 200。

第三步用户确认选中方案时锁定该候选，进入第四步时只发一次 POST /api/library/confirm。请在 prototype/app.js 的 remember 中另存 {resultId: data.resultId, downloads: data.downloads}，直接以此为请求体，可选加 name。downloads 必须原样含 pdfUrl、musicXmlUrl 两条 /api/results/ 相对地址，不能用 blob URL。不要在预览、取消、切换时调用。重复确认同一 ID 返回已有详情，保留改名与保存时间。重新生成的新 ID 视为新结果。

- GET /api/library 返回 {items: [...]}，最新在前。摘要含 id（等于 resultId）、name、savedAt（UTC ISO）、start/end（从 1 起含两端）、measures（选段 [{id,label}]，保留谱面编号）、hand、handSize、mode、strategy。
- GET /api/library/{id} 和确认成功均直接返回摘要加 systems、downloads，结构沿用生成响应，地址前缀为 /api/library/{id}/，相对当前服务解析。无需原图。显示名称请用 textContent。
- POST /api/library/{id}/rename 传 {name}，去首尾空白后 1–80 字符，返回摘要。
- POST /api/library/{id}/delete 传 {}，返回 {deleted:true}。删除后旧确认无法恢复，页面已持有的下载不受影响。

错误 {code,error}。400 invalid_request 检查字段或方案配对，404 not_found 刷新列表，410 result_expired 表示未保存的候选已淘汰或记录已删，保留页面下载，请用户重新生成、核对再确认，禁止自动替换。503 library_unavailable 或网络失败显示保存未确认并允许原请求重试，不阻断当前下载。旧版本地历史无真实资源时不可导入或显示为已保存。
