{{- define "banque.labels" -}}
app.kubernetes.io/name: banque-miniature
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Values.image.tag | default .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
role: {{ .Values.role }}
pays: {{ .Values.pays }}
{{- end }}

{{- define "banque.selector" -}}
app.kubernetes.io/name: banque-miniature
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
