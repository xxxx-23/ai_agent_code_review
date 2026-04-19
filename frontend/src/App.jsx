import { useMemo, useState } from 'react';
import { DiffEditor } from '@monaco-editor/react';

const API_BASE_URL = 'http://localhost:8000';

const LANGUAGE_MAP = {
  py: 'python',
  js: 'javascript',
  jsx: 'javascript',
  ts: 'typescript',
  tsx: 'typescript',
  json: 'json',
  css: 'css',
  scss: 'scss',
  md: 'markdown',
};

function detectLanguage(filePath = '') {
  const extension = filePath.split('.').pop()?.toLowerCase();
  return LANGUAGE_MAP[extension] || 'plaintext';
}

function App() {
  const [mode, setMode] = useState('local');
  const [filePath, setFilePath] = useState('frontend/src/App.jsx');
  const [repoName, setRepoName] = useState('');
  const [prNumber, setPrNumber] = useState('');
  const [autoCommit, setAutoCommit] = useState(true);
  const [loading, setLoading] = useState(false);
  const [thought, setThought] = useState('');
  const [files, setFiles] = useState({});
  const [fileOrder, setFileOrder] = useState([]);
  const [activeFile, setActiveFile] = useState('');
  const [summary, setSummary] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');

  const activeReview = useMemo(() => {
    if (!activeFile) return null;
    return files[activeFile] || null;
  }, [activeFile, files]);

  const resetReviewState = () => {
    setThought('');
    setFiles({});
    setFileOrder([]);
    setActiveFile('');
    setSummary(null);
    setErrorMessage('');
  };

  const upsertFileReview = (path, patch) => {
    if (!path) return;

    setFiles((prev) => ({
      ...prev,
      [path]: {
        filePath: path,
        language: patch.language || prev[path]?.language || detectLanguage(path),
        status: patch.status || prev[path]?.status || 'reviewing',
        oldCode: patch.oldCode ?? prev[path]?.oldCode ?? '',
        newCode: patch.newCode ?? prev[path]?.newCode ?? '',
        changed: patch.changed ?? prev[path]?.changed ?? false,
        diff: patch.diff ?? prev[path]?.diff ?? '',
        remoteUpdateStatus: patch.remoteUpdateStatus ?? prev[path]?.remoteUpdateStatus ?? 'pending',
        remoteUpdateError: patch.remoteUpdateError ?? prev[path]?.remoteUpdateError ?? '',
        commitUrl: patch.commitUrl ?? prev[path]?.commitUrl ?? '',
        commitSha: patch.commitSha ?? prev[path]?.commitSha ?? '',
      },
    }));

    setFileOrder((prev) => (prev.includes(path) ? prev : [...prev, path]));
    setActiveFile((prev) => prev || path);
  };

  const appendThought = (path, content) => {
    const prefix = mode === 'pr' && path ? `[${path}] ` : '';
    setThought((prev) => prev + prefix + content);
  };

  const handleStreamEvent = (data) => {
    const path = data.file_path;

    switch (data.type) {
      case 'review_start':
        setSummary(data);
        break;
      case 'file_start':
        upsertFileReview(path, {
          status: 'reviewing',
          language: data.language,
        });
        break;
      case 'old_code':
        upsertFileReview(path, {
          oldCode: data.content,
          language: data.language,
          status: 'reviewing',
        });
        break;
      case 'new_code':
        upsertFileReview(path, {
          newCode: data.content,
          language: data.language,
          changed: Boolean(data.changed),
          status: 'completed',
        });
        break;
      case 'file_complete':
        upsertFileReview(path, {
          changed: Boolean(data.changed),
          diff: data.diff || '',
          remoteUpdateStatus: data.remote_update_status || 'unknown',
          remoteUpdateError: data.remote_update_error || '',
          commitUrl: data.commit_url || '',
          commitSha: data.commit_sha || '',
          status: 'completed',
        });
        break;
      case 'review_complete':
        setSummary(data);
        break;
      case 'thought':
      case 'tool':
      case 'tool_output':
        appendThought(path, data.content || '');
        break;
      case 'error':
        setErrorMessage(data.content || '审查过程中发生未知错误。');
        break;
      default:
        break;
    }
  };

  const consumeStream = async (response) => {
    if (!response.ok) {
      throw new Error(`请求失败，状态码: ${response.status}`);
    }

    if (!response.body) {
      throw new Error('浏览器不支持流式响应。');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split('\n\n');
      buffer = chunks.pop() || '';

      chunks.forEach((chunk) => {
        const payload = chunk
          .split('\n')
          .filter((line) => line.startsWith('data: '))
          .map((line) => line.slice(6))
          .join('\n');

        if (!payload) return;
        handleStreamEvent(JSON.parse(payload));
      });
    }

    const tail = buffer.trim();
    if (tail.startsWith('data: ')) {
      handleStreamEvent(JSON.parse(tail.slice(6)));
    }
  };

  const handleReview = async () => {
    resetReviewState();
    setLoading(true);

    try {
      let endpoint = `${API_BASE_URL}/api/review/stream`;
      let body = { file_path: filePath };

      if (mode === 'pr') {
        endpoint = `${API_BASE_URL}/api/github/review/stream`;
        body = {
          repo_name: repoName.trim(),
          pr_number: Number(prNumber),
          auto_commit: autoCommit,
        };
      }

      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

      await consumeStream(response);
    } catch (error) {
      setErrorMessage(`审查失败: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const canSubmit =
    mode === 'local'
      ? Boolean(filePath.trim())
      : Boolean(repoName.trim()) && Boolean(prNumber.trim());

  return (
    <div style={styles.container}>
      <header style={styles.header}>
        <h1 style={styles.title}>AI Code Review Agent</h1>
        <p style={styles.subtitle}>
          支持本地文件流式审查，也支持按 GitHub PR 拉取变更文件、逐个诊断、自动修复并回写结果。
        </p>
      </header>

      <section style={styles.modeSwitch}>
        <button
          type="button"
          onClick={() => setMode('local')}
          style={mode === 'local' ? styles.activeTab : styles.tab}
        >
          本地文件审查
        </button>
        <button
          type="button"
          onClick={() => setMode('pr')}
          style={mode === 'pr' ? styles.activeTab : styles.tab}
        >
          GitHub PR 审查
        </button>
      </section>

      <section style={styles.formCard}>
        {mode === 'local' ? (
          <div style={styles.formGrid}>
            <input
              type="text"
              value={filePath}
              onChange={(event) => setFilePath(event.target.value)}
              placeholder="输入待审查文件路径"
              style={styles.input}
            />
          </div>
        ) : (
          <div style={styles.formGrid}>
            <input
              type="text"
              value={repoName}
              onChange={(event) => setRepoName(event.target.value)}
              placeholder="owner/repo"
              style={styles.input}
            />
            <input
              type="number"
              value={prNumber}
              onChange={(event) => setPrNumber(event.target.value)}
              placeholder="PR 编号"
              style={styles.input}
            />
            <label style={styles.checkboxLabel}>
              <input
                type="checkbox"
                checked={autoCommit}
                onChange={(event) => setAutoCommit(event.target.checked)}
              />
              自动提交修复到 PR 分支
            </label>
          </div>
        )}

        <button
          type="button"
          onClick={handleReview}
          disabled={loading || !canSubmit}
          style={loading || !canSubmit ? styles.buttonDisabled : styles.button}
        >
          {loading ? 'Agent 正在流式审查中...' : '开始诊断'}
        </button>
      </section>

      {errorMessage && <section style={styles.errorBox}>{errorMessage}</section>}

      {summary && (
        <section style={styles.summaryCard}>
          <h3 style={styles.sectionTitle}>任务摘要</h3>
          <div style={styles.summaryGrid}>
            {summary.repo_name && <span>仓库：{summary.repo_name}</span>}
            {summary.pr_number && <span>PR：#{summary.pr_number}</span>}
            {typeof summary.reviewed_files === 'number' && <span>已审查文件：{summary.reviewed_files}</span>}
            {typeof summary.changed_files === 'number' && <span>已修复文件：{summary.changed_files}</span>}
            {summary.comment_url && (
              <a href={summary.comment_url} target="_blank" rel="noreferrer" style={styles.link}>
                查看 GitHub 评论
              </a>
            )}
          </div>
        </section>
      )}

      <main style={styles.main}>
        <section style={styles.section}>
          <h3 style={styles.sectionTitle}>Agent 实时思考链</h3>
          <div style={styles.thoughtBox}>
            {thought || '任务开始后，这里会持续显示 Agent 的推理过程与工具调用状态。'}
          </div>
        </section>

        {fileOrder.length > 0 && (
          <section style={styles.section}>
            <h3 style={styles.sectionTitle}>审查文件</h3>
            <div style={styles.fileTabs}>
              {fileOrder.map((path) => {
                const fileReview = files[path];
                return (
                  <button
                    key={path}
                    type="button"
                    onClick={() => setActiveFile(path)}
                    style={activeFile === path ? styles.activeFileTab : styles.fileTab}
                  >
                    {path}
                    {fileReview?.changed ? ' · 已修改' : ''}
                  </button>
                );
              })}
            </div>
          </section>
        )}

        {activeReview && (
          <>
            <section style={styles.section}>
              <h3 style={styles.sectionTitle}>文件状态</h3>
              <div style={styles.metaCard}>
                <span>当前文件：{activeReview.filePath}</span>
                <span>状态：{activeReview.status}</span>
                <span>远端回写：{activeReview.remoteUpdateStatus}</span>
                {activeReview.commitUrl && (
                  <a href={activeReview.commitUrl} target="_blank" rel="noreferrer" style={styles.link}>
                    查看提交
                  </a>
                )}
                {activeReview.remoteUpdateError && (
                  <span style={styles.inlineError}>{activeReview.remoteUpdateError}</span>
                )}
              </div>
            </section>

            <section style={styles.section}>
              <h3 style={styles.sectionTitle}>代码差异</h3>
              <div style={styles.editorWrapper}>
                <DiffEditor
                  height="560px"
                  language={activeReview.language || 'plaintext'}
                  original={activeReview.oldCode || ''}
                  modified={activeReview.newCode || activeReview.oldCode || ''}
                  theme="vs-dark"
                  options={{
                    fontSize: 14,
                    readOnly: true,
                    minimap: { enabled: false },
                    wordWrap: 'on',
                  }}
                />
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}

const styles = {
  container: {
    padding: '24px',
    maxWidth: '1280px',
    margin: '0 auto',
    fontFamily: 'Inter, system-ui, sans-serif',
    color: '#e5e7eb',
  },
  header: {
    marginBottom: '24px',
  },
  title: {
    marginBottom: '8px',
    fontSize: '2.5rem',
    color: '#f9fafb',
  },
  subtitle: {
    margin: 0,
    color: '#9ca3af',
    lineHeight: 1.6,
  },
  modeSwitch: {
    display: 'flex',
    gap: '12px',
    marginBottom: '16px',
  },
  tab: {
    padding: '10px 18px',
    borderRadius: '10px',
    border: '1px solid #374151',
    backgroundColor: '#111827',
    color: '#d1d5db',
    cursor: 'pointer',
  },
  activeTab: {
    padding: '10px 18px',
    borderRadius: '10px',
    border: '1px solid #2563eb',
    backgroundColor: '#1d4ed8',
    color: '#ffffff',
    cursor: 'pointer',
  },
  formCard: {
    display: 'flex',
    flexDirection: 'column',
    gap: '16px',
    padding: '20px',
    marginBottom: '20px',
    borderRadius: '16px',
    backgroundColor: '#111827',
    border: '1px solid #1f2937',
  },
  formGrid: {
    display: 'flex',
    gap: '12px',
    flexWrap: 'wrap',
    alignItems: 'center',
  },
  input: {
    flex: '1 1 280px',
    padding: '12px 14px',
    borderRadius: '10px',
    border: '1px solid #374151',
    backgroundColor: '#0f172a',
    color: '#f9fafb',
  },
  checkboxLabel: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    color: '#d1d5db',
  },
  button: {
    width: 'fit-content',
    padding: '12px 24px',
    borderRadius: '10px',
    border: 'none',
    backgroundColor: '#2563eb',
    color: '#ffffff',
    cursor: 'pointer',
    fontWeight: 600,
  },
  buttonDisabled: {
    width: 'fit-content',
    padding: '12px 24px',
    borderRadius: '10px',
    border: 'none',
    backgroundColor: '#475569',
    color: '#cbd5e1',
    cursor: 'not-allowed',
    fontWeight: 600,
  },
  errorBox: {
    padding: '14px 16px',
    marginBottom: '20px',
    borderRadius: '12px',
    backgroundColor: '#7f1d1d',
    color: '#fee2e2',
  },
  summaryCard: {
    padding: '18px 20px',
    marginBottom: '20px',
    borderRadius: '16px',
    backgroundColor: '#0f172a',
    border: '1px solid #1e293b',
  },
  summaryGrid: {
    display: 'flex',
    gap: '16px',
    flexWrap: 'wrap',
    color: '#cbd5e1',
  },
  main: {
    display: 'flex',
    flexDirection: 'column',
    gap: '20px',
  },
  section: {
    padding: '20px',
    borderRadius: '16px',
    backgroundColor: '#111827',
    border: '1px solid #1f2937',
  },
  sectionTitle: {
    marginTop: 0,
    marginBottom: '14px',
    color: '#f9fafb',
  },
  thoughtBox: {
    minHeight: '180px',
    padding: '16px',
    borderRadius: '12px',
    backgroundColor: '#020617',
    color: '#d1d5db',
    whiteSpace: 'pre-wrap',
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
    lineHeight: 1.6,
  },
  fileTabs: {
    display: 'flex',
    gap: '10px',
    flexWrap: 'wrap',
  },
  fileTab: {
    padding: '10px 14px',
    borderRadius: '10px',
    border: '1px solid #334155',
    backgroundColor: '#0f172a',
    color: '#cbd5e1',
    cursor: 'pointer',
  },
  activeFileTab: {
    padding: '10px 14px',
    borderRadius: '10px',
    border: '1px solid #2563eb',
    backgroundColor: '#1d4ed8',
    color: '#ffffff',
    cursor: 'pointer',
  },
  metaCard: {
    display: 'flex',
    gap: '16px',
    flexWrap: 'wrap',
    color: '#cbd5e1',
  },
  inlineError: {
    color: '#fca5a5',
  },
  editorWrapper: {
    borderRadius: '12px',
    overflow: 'hidden',
    border: '1px solid #374151',
  },
  link: {
    color: '#60a5fa',
  },
};

export default App;
