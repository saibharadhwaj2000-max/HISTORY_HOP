import re,html,pathlib
p=pathlib.Path('WEEK2_DOCUMENTATION')
t=(p/'WEEK2_COMPLETE_TECHNICAL_REPORT.txt').read_text()
s=re.split(r'SECTION (\d+) - (.*)\n',t)
out=['''<html><head><meta charset="utf-8"><style>
body,p,td{font-family:Calibri;font-size:11pt;color:#233950}p{margin:0 0 5pt}
h1{font-family:Calibri;color:#133459;font-size:24pt;margin:0 0 14pt}
h2{font-family:Calibri;color:#08776F;font-size:15pt;margin:14pt 0 6pt}
table{border-collapse:collapse;width:100%}td{padding:5pt;border:1px solid #c6d8df}b{color:#095e62}
</style></head><body>
<p><b>WEEK 02 &nbsp; / &nbsp; TECHNICAL REPORT &nbsp; / &nbsp; 21 DECEMBER 2026</b></p>
<h1 style="font-size:42pt">HistoryHop</h1>
<h2>From current headlines to historical timelines</h2>
<p>HistoryHop lets readers search government and science news, then trace a topic through dated events linked to their sources. The dashboard combines Press Information Bureau (PIB) and NASA articles with historical material from Wikipedia.</p>
<h2>Week 2 results</h2>''']
def table(rows):
 out.append('<table>'+''.join('<tr>'+''.join('<td bgcolor="'+('#D7EFEC' if not i else '#F3F7FA')+'">'+x+'</td>' for x in r)+'</tr>' for i,r in enumerate(rows))+'</table>')
table([['Search example','News','Timeline'],['NASA · Past 6 Months','9 stories','Not requested'],['Artificial Intelligence · Entire Search','9 stories','59 events, 1863–2026']])
out.append('''<p>All 53 automated tests passed in the recorded run. The historical example used a cached timeline. An uncached probe returned no events, so successful requests alone cannot establish the quality of the results.</p>
<h2>Submission details</h2>''')
table([['Prepared by','[Student name]     [Registration number]'],['Institution','[College or university]'],['Programme','[Department, course and semester]'],['Supervisor','[Guide or faculty member]'],['Submission date','[Day month year]']])
out.append('<h2>Reading guide</h2><p>Sections 1–7 cover the build and demonstration. Sections 8–15 describe data storage, the dashboard and the API. Sections 16–22 explain retrieval and execution. Sections 23–28 present tests, limitations and supporting files.</p><p>Figures reflect the Week 2 evidence files. Scheduled collection changes database counts over time. Bracketed fields are editable.</p>')
pages={1:'Implementation overview',3:'Architecture and demonstration',5:'Services and setup',8:'Sources and preparation',10:'Storage and persistence',12:'Dashboard and backend',15:'API and agent behaviour',17:'Retrieval and evaluation',21:'Prototype and test results',24:'Performance and corrections',27:'Findings and evidence'}
for k in range(1,len(s),3):
 n=int(s[k]); title=s[k+1].strip().capitalize().replace('Api ','API ').replace('week 2','Week 2')
 if n in pages:out.append('<br clear="all" style="page-break-before:always"><h1>'+pages[n]+'</h1>')
 out.append(f'<h2>{n:02} &nbsp; {title}</h2>')
 if n==1:
  out.append('<p><b>Objective</b> &nbsp; Give readers one place to find recent reporting and investigate earlier events without entering the same topic twice.</p>')
 if n==3:table([['Browser','FastAPI','SQLite'],['Search form →','Validate and route →','Filter articles'],['Timeline ←','Check evidence ←','Reuse saved events or retrieve Wikipedia text']])
 if n==7:out.append('<p><b>Repository record</b> &nbsp; [Repository URL] &nbsp; [Branch] &nbsp; [Commit or release]</p>')
 if n==10:out.append('<p><b>Snapshot note</b> &nbsp; A later read-only count found 5,582 articles, 18 more than the original measurement below.</p>')
 if n==24:
  table([['Local request','Success','Median','Timeline'],['Recent · NASA','5/5','44.2 ms','Not requested'],['Entire · uncached probe','3/3','6,523 ms','No events'],['Entire · cached','3/3','57.7 ms','59 events']])
  out.append('<p>PowerShell measured elapsed time around Invoke-RestMethod on localhost. The uncached query added “evidence probe” to “Artificial Intelligence”. The queries and outputs differed, so these medians cannot isolate the effect of caching.</p>')
  continue
 if n==26:
  table([['Contributor','Work completed','Supporting file or test'],['[Name]','[Describe responsibility]','[Evidence]'],['[Name]','[Describe responsibility]','[Evidence]']])
  out.append('<p>The project files do not identify individual authors. Confirm assignments before submission.</p>')
  continue
 body=s[k+2].strip().replace('C:\\Users\\HELLO\\Downloads\\Always-on-Hacker-News-Briefing-Agent-main\\Always-on-Hacker-News-Briefing-Agent-main\\','').replace('Historical timeline generation remains older than six months.','Historical events can predate the six-month news window.').replace('Reason: current workspace is not a Git repository and git is unavailable.','The supplied snapshot does not establish the repository or revision.').replace('No unsupported defects are claimed.','')
 lines=[]
 for line in body.splitlines():
  if lines and line and (lines[-1].endswith((',', '->')) or (not lines[-1].endswith(('.',':','}')) and re.match('[a-z]',line) and not line.startswith(('http','test_','python ','web/')))):
   lines[-1]+=' '+line
  else:lines.append(line)
 for line in lines:
  if not line:continue
  a=html.escape(line).replace('-&gt;','→')
  if line.startswith('http'):a='<a href="'+a+'">'+a+'</a>'
  else:a=re.sub('^([^:]{1,40}): ',r'<b>\1</b> &nbsp; ',a)
  out.append('<p>'+a+'</p>')
 if n==2:out.append('<p><b>Local dashboard</b> &nbsp; <a href="http://127.0.0.1:8500/">http://127.0.0.1:8500/</a></p>')
 if n==27:out.append('<p><b>Conclusion</b> &nbsp; The prototype demonstrates both search paths locally. A useful next test would compare the same topics with and without cached results and have reviewers check each event against its quotation and date.</p>')
pathlib.Path('week2-build.html').write_text(''.join(out)+'</body></html>',encoding='utf-8-sig')
