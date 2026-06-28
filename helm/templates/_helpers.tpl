{{- define "aiops-quality.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "aiops-quality.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "aiops-quality.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "aiops-quality.labels" -}}
app.kubernetes.io/name: {{ include "aiops-quality.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "aiops-quality.selectorLabels" -}}
app.kubernetes.io/name: {{ include "aiops-quality.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
