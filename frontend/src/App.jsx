import React, { useState } from 'react';
import { DiffEditor } from '@monaco-editor/react'; // 引入专业编辑器

function App() {
  const [filePath, setFilePath] = useState('test_buggy.py');
  const [loading, setLoading] = useState(false);
  
  // 细粒度状态管理
  const [thought, setThought] = useState(''); 
  const [oldCode, setOldCode] = useState('');
  const [newCode, setNewCode] = useState('');

  const handleReview = async () => {
    setLoading(true);
    setThought('');
    setOldCode('');
    setNewCode('');

    try {
      // 必须使用 fetch 才能处理流式数据
      const response = await fetch('http://localhost:8000/api/review/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_path: filePath }),
      });

      const reader = response.body.getReader();
      const decoder = new TextDecoder();

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = JSON.parse(line.slice(6));
            // 实时分发数据到不同状态
            if (data.type === 'thought' || data.type === 'tool' || data.type === 'tool_output') {
              setThought(prev => prev + data.content);
            } else if (data.type === 'old_code') {
              setOldCode(data.content);
            } else if (data.type === 'new_code') {
              setNewCode(data.content);
            }
          }
        }
      }
    } catch (error) {
      alert("审查失败: " + error.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={styles.container}>
      <header style={styles.header}>
        <h1 style={styles.title}>🚀 AI Code Review Agent</h1>
        <div style={styles.inputGroup}>
          <input 
            type="text" value={filePath}
            onChange={(e) => setFilePath(e.target.value)}
            style={styles.input}
          />
          <button onClick={handleReview} disabled={loading} style={styles.button}>
            {loading ? 'Agent 正在思考修复...' : '开始诊断'}
          </button>
        </div>
      </header>

      <main style={styles.main}>
        {thought && (
          <section style={styles.section}>
            <h3>🧠 Agent 实时思考链</h3>
            <div style={styles.thoughtBox}>{thought}</div>
          </section>
        )}

        {oldCode && newCode && (
          <section style={styles.section}>
            <h3>🔍 专业代码对比 (Monaco Diff)</h3>
            <div style={styles.editorWrapper}>
              <DiffEditor
                height="500px"
                language="python"
                original={oldCode}
                modified={newCode}
                theme="vs-dark"
                options={{ fontSize: 14, readOnly: true, minimap: { enabled: false } }}
              />
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

const styles = {
  container: { padding: '20px', maxWidth: '1200px', margin: '0 auto', fontFamily: 'Inter, system-ui' },
  header: { textAlign: 'center', marginBottom: '40px' },
  title: { fontSize: '2.5rem', color: '#2c3e50' },
  inputGroup: { display: 'flex', gap: '10px', justifyContent: 'center' },
  input: { padding: '12px', width: '400px', borderRadius: '8px', border: '1px solid #ddd' },
  button: { padding: '12px 24px', borderRadius: '8px', cursor: 'pointer', backgroundColor: '#007bff', color: '#fff', border: 'none' },
  section: { marginBottom: '30px' },
  thoughtBox: { 
    padding: '15px', backgroundColor: '#1e1e1e', color: '#d4d4d4', 
    borderLeft: '4px solid #007bff', whiteSpace: 'pre-wrap', 
    fontFamily: 'monospace', borderRadius: '0 8px 8px 0' 
  },
  editorWrapper: { border: '1px solid #444', borderRadius: '8px', overflow: 'hidden' }
};

export default App;