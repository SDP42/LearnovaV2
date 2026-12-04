import shutil

import pytest

from learnova.labs import auto

node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


@node
def test_lab_that_crashes_on_load_is_rejected():
    js = "const PRESETS=[{input:{m:2}}];function fill(i){$('#m').val(i.m)}function readInputs(){return {}}function build(i){return []}"
    assert "val is not a function" in auto._node_run(js)


@node
def test_working_lab_passes():
    js = ("const PRESETS=[{input:{m:2}}];function fill(i){$('#m').value=i.m}function readInputs(){return {m:+$('#m').value}}"
          "function build(i){return [{k:'Set',view:'',explain:''},{k:'Answer',view:'',explain:String(i.m*2)}]}")
    assert auto._node_run(js) is None


@node
def test_simulation_that_never_moves_is_rejected():
    js = ("const PRESETS=[{name:'still',input:{}}];function fill(i){}function readInputs(){return {}}"
          "function build(i){const v=t=>`<svg><rect x=\"10\"/><text>t=${t}</text></svg>`;"
          "return [0,1,2,3].map(t=>({k:t<3?'t':'Answer',view:v(t),explain:''}))}")
    assert "does not change" in auto._node_run(js)


def test_formula_slides_are_simulatable():
    assert auto.simulatable("Second Law of Motion", "F = m × a: a force on a mass gives an acceleration")
    assert not auto.simulatable("Agenda", "Introduction, history and summary")


def test_latex_in_a_lab_is_rejected():
    obj = {"title": "T Lab", "inputs": "<div></div>", "js": "const PRESETS=[];function fill(){}function readInputs(){}function build(){return '$v = \\\\frac{d}{t}$'}"}
    assert "LaTeX" in auto._lab_problem(obj)


def test_engine_keeps_bold_inside_a_drawing():
    from learnova.labs.engine import ENGINE

    assert "function svgSafe" in ENGINE and "svgSafe(f.view" in ENGINE
