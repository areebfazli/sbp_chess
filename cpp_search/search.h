#ifndef SEARCH_H
#define SEARCH_H
#include "thc.h"
#include <string>
#include <utility>

#include <vector>

enum TTFlag { TT_EXACT, TT_LOWERBOUND, TT_UPPERBOUND };
struct TTEntry {
    uint64_t hash;
    float score;
    int depth;
    TTFlag flag;
    thc::Move best_move;
};
const int TT_SIZE = 1048576;
extern TTEntry tt[TT_SIZE];
void clear_tt();


std::pair<float, std::string> search(thc::ChessRules& cr, int depth);
std::pair<float, std::string> search_semantic(thc::ChessRules& board, int depth, const std::vector<std::pair<std::string, float>>& candidates);
float quiescence_search(thc::ChessRules &board, float alpha, float beta, bool is_maximizing, bool my_color, int qs_depth);

#endif
