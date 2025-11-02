import json
import base64
import os
import sys
import tempfile
from typing import Dict, List, Optional

try:
    import streamlit as st
    STREAMLIT_AVAILABLE = True
except ModuleNotFoundError:
    STREAMLIT_AVAILABLE = False

STDIN_IS_INTERACTIVE = sys.stdin.isatty()

class ProjectPhaseAgentLocal:
    def __init__(self):
        self.tasks: Dict[str, List[str]] = {
            "Visión": [
                "Definir objetivos del proyecto",
                "Identificar stakeholders",
                "Establecer criterios de éxito"
            ],
            "Planeación": [
                "Diseñar cronograma",
                "Asignar recursos",
                "Definir responsables"
            ],
            "Ejecución": [
                "Implementar plan de acción",
                "Monitorear progreso",
                "Ajustar desviaciones"
            ]
        }

    def add_phase(self, phase_name: str, tasks: Optional[List[str]] = None):
        if tasks is None:
            tasks = []
        self.tasks[phase_name] = tasks

    def get_phases(self) -> List[str]:
        return list(self.tasks.keys())

    def get_tasks(self, phase: str) -> List[str]:
        return self.tasks.get(phase, [])


class ProjectState:
    def __init__(self, agent: ProjectPhaseAgentLocal):
        self.agent = agent
        self.current_phase: str = "Visión"
        self.completed: Dict[str, set] = {phase: set() for phase in self.agent.get_phases()}
        self.uploaded_files: Dict[str, Dict[int, List[Dict[str, bytes]]]] = {phase: {} for phase in self.agent.get_phases()}
        self.log: List[str] = []

    def ensure_phase_initialized(self, phase: str):
        self.completed.setdefault(phase, set())
        self.uploaded_files.setdefault(phase, {})

    def toggle_task(self, phase: str, index: int, checked: bool):
        self.ensure_phase_initialized(phase)
        if checked:
            self.completed[phase].add(index)
            self.log.append(f"Tarea {index} en '{phase}' marcada como COMPLETADA")
        else:
            self.completed[phase].discard(index)
            self.log.append(f"Tarea {index} en '{phase}' desmarcada")

    def next_task(self, phase: str):
        tasks = self.agent.get_tasks(phase)
        completed = self.completed.get(phase, set())
        for i, t in enumerate(tasks):
            if i not in completed:
                self.log.append(f"Siguiente tarea en '{phase}' -> {t}")
                return i, t
        self.log.append(f"No quedan tareas pendientes en '{phase}'")
        return None, None

    def upload_file_for_task(self, phase: str, index: int, name: str, data: bytes):
        self.ensure_phase_initialized(phase)
        dest = self.uploaded_files.setdefault(phase, {})
        dest.setdefault(index, [])
        dest[index].append({"name": name, "data": data})
        self.log.append(f"Archivo '{name}' subido para tarea {index} en '{phase}'")

    def to_serializable(self) -> Dict:
        return {
            "current_phase": self.current_phase,
            "completed": {p: list(idx) for p, idx in self.completed.items()},
            "uploaded_files": {
                p: {
                    str(i): [{"name": f["name"], "data_b64": base64.b64encode(f["data"]).decode()} for f in files]
                    for i, files in mapping.items()
                }
                for p, mapping in self.uploaded_files.items()
            }
        }

    def save_to_file(self, filename: str = "project_state.json"):
        try:
            serializable = self.to_serializable()
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(serializable, f, ensure_ascii=False, indent=2)
            self.log.append(f"Estado guardado en {filename}")
        except Exception as e:
            self.log.append(f"Error al guardar estado en {filename}: {e}")

    def load_from_file(self, filename: str = "project_state.json"):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.current_phase = data.get("current_phase", self.current_phase)
            self.completed = {p: set(v) for p, v in data.get("completed", {}).items()}
            uf = {}
            for p, mapping in data.get("uploaded_files", {}).items():
                uf[p] = {}
                for i_str, files in mapping.items():
                    i = int(i_str)
                    uf[p][i] = []
                    for f in files:
                        uf[p][i].append({"name": f["name"], "data": base64.b64decode(f["data_b64"])})
            self.uploaded_files = uf
            self.log.append(f"Estado cargado desde {filename}")
        except FileNotFoundError:
            self.log.append(f"Archivo {filename} no encontrado")
        except Exception as e:
            self.log.append(f"Error al cargar estado desde {filename}: {e}")


def run_streamlit_app(state: ProjectState):
    #st.set_option('deprecation.showfileUploaderEncoding', False)
    st.set_page_config(page_title="Gestor Inteligente de Proyecto", layout="wide")

    if "ps_state" not in st.session_state:
        st.session_state.ps_state = state

    ps: ProjectState = st.session_state.ps_state
    agent = ps.agent

    st.sidebar.header("Controles del proyecto")
    phases = agent.get_phases()
    index = phases.index(ps.current_phase) if ps.current_phase in phases else 0
    selected_phase = st.sidebar.selectbox("Selecciona fase", phases, index=index)
    if selected_phase != ps.current_phase:
        ps.current_phase = selected_phase
        ps.log.append(f"Fase seleccionada: {selected_phase}")

    st.title("🧭 Gestor Inteligente de Proyecto - Prototipo")
    st.caption("Marca tareas, sube documentos por tarea y exporta el estado del proyecto.")

    current_phase = ps.current_phase
    tasks = agent.get_tasks(current_phase)
    completed_count = len(ps.completed.get(current_phase, set()))
    total = len(tasks)
    progress_pct = int((completed_count / total) * 100) if total > 0 else 0
    st.progress(progress_pct / 100)
    st.write(f"Progreso: {completed_count} / {total}  ({progress_pct}%)")

    for i, t in enumerate(tasks):
        cols = st.columns([0.05, 0.75, 0.2])
        checked = i in ps.completed.get(current_phase, set())
        new_checked = cols[0].checkbox("", value=checked, key=f"chk_{current_phase}_{i}")
        if new_checked != checked:
            ps.toggle_task(current_phase, i, new_checked)
        cols[1].markdown(f"**Tarea {i+1}:** {t}")

        uploaded = cols[2].file_uploader("Subir", accept_multiple_files=True, key=f"u_{current_phase}_{i}")
        if uploaded:
            for uf in uploaded:
                ps.upload_file_for_task(current_phase, i, uf.name, uf.getvalue())

    if st.sidebar.button("Guardar estado"):
        ps.save_to_file()
        st.sidebar.success("Estado guardado")

    if st.sidebar.button("Cargar estado"):
        ps.load_from_file()
        st.sidebar.success("Estado cargado")

    with st.expander("Mostrar log"):
        for e in ps.log[::-1]:
            st.write(e)


if __name__ == "__main__":
    agent = ProjectPhaseAgentLocal()
    state = ProjectState(agent)

    if STREAMLIT_AVAILABLE:
        run_streamlit_app(state)
    else:
        print("Instala streamlit con: pip install streamlit")
