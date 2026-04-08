# 前端开发命名规范

## 变量与函数

- **驼峰命名法**：变量、函数、实例名统一使用 `lowerCamelCase`（如：`userInfo`, `fetchData`）。
- **组件命名**：React/Vue 组件名必须使用 `PascalCase`（如：`UserProfileCard`）。
- **常量命名**：全局常量使用全大写加下划线（如：`MAX_RETRY_COUNT`）。

## 布尔值命名

- 布尔变量应带有前缀（如：`is`, `has`, `should`, `can`）。
  - _正确示例_：`isVisible`, `hasError`
  - _错误示例_：`visible`, `error`

# 组件开发规范

## Hooks 使用限制

- 禁止在循环、条件判断或嵌套函数中调用 Hooks。
- 自定义 Hook 必须以 `use` 开头。

## 性能优化

- 避免在 Render 函数中直接定义匿名函数（除非性能无关紧要）。
- 对于昂贵的计算，必须使用 `useMemo` 进行包裹。
- 所有的 `useEffect` 必须明确声明依赖项，严禁使用空依赖项（除非确实只在 Mount 时执行一次）。

## 状态管理

- 优先使用局部状态（useState），仅在跨组件层级超过 3 层时考虑全局状态。

# AI 辅助开发规范

## 注释规范

- 复杂的逻辑块必须包含 JSDoc 注释，以便 AI Agent 能够准确提取语义。
- 函数必须标明参数类型（TS）或 PropTypes。

## 错误处理

- 所有的异步调用（Promise/Async-Await）必须使用 `try-catch` 块包裹。
- 捕获错误后，必须有明确的用户侧提示或日志记录。
