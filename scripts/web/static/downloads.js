const exportData = document.getElementById('report-exports');
if (exportData) {
  const reports = JSON.parse(exportData.textContent);
  for (const button of document.querySelectorAll('[data-export]')) {
    button.addEventListener('click', () => {
      const format = button.dataset.export;
      const type = format === 'html' ? 'text/html' : 'text/markdown';
      const url = URL.createObjectURL(new Blob([reports[format]], { type: `${type}; charset=utf-8` }));
      const download = document.createElement('a');
      download.href = url;
      download.download = `${exportData.dataset.filename}.${format}`;
      download.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
}
