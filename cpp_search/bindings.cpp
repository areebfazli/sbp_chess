#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include "search.h"
#include "evaluate.h"
#include "thc.h"
#include <vector>

namespace py = pybind11;

struct Engine {
    thc::ChessRules cr;
    std::vector<thc::Move> move_history;

    Engine(const std::string& fen) {
        cr.Forsyth(fen.c_str());
    }

    void push_uci(const std::string& move_str) {
        thc::Move mv;
        mv.TerseIn(&cr, move_str.c_str());
        cr.PushMove(mv);
        move_history.push_back(mv);
    }

    void pop() {
        if (!move_history.empty()) {
            cr.PopMove(move_history.back());
            move_history.pop_back();
        }
    }

    float evaluate(bool my_color) {
        return evaluate_position(cr, my_color);
    }

    int see(int square, bool attacker_color) {
        return static_exchange_evaluation(cr, square, attacker_color);
    }

    float quiescence(float alpha, float beta, bool is_maximizing, bool my_color) {
        return quiescence_search(cr, alpha, beta, is_maximizing, my_color, 0);
    }

    std::pair<float, std::string> search_engine(int depth) {
        return search(cr, depth);
    }

    std::pair<float, std::string> search_semantic(int depth, const std::vector<std::pair<std::string, float>>& candidates) {
        return ::search_semantic(cr, depth, candidates);
    }
};

PYBIND11_MODULE(cpp_search, m) {
    m.doc() = "C++ chess search module using thc";
    
    m.def("clear_tt", &clear_tt);
    
    py::class_<Engine>(m, "Engine")
        .def(py::init<const std::string &>(), py::arg("fen"))
        .def("push_uci", &Engine::push_uci, py::arg("move_str"))
        .def("pop", &Engine::pop)
        .def("evaluate", &Engine::evaluate, py::arg("my_color"))
        .def("see", &Engine::see, py::arg("square"), py::arg("attacker_color"))
        .def("quiescence", &Engine::quiescence, py::arg("alpha"), py::arg("beta"), py::arg("is_maximizing"), py::arg("my_color"))
        .def("search", &Engine::search_engine, py::arg("depth"))
        .def("search_semantic", &Engine::search_semantic, py::arg("depth"), py::arg("candidates"));
}
