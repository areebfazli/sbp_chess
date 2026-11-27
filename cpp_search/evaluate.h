#ifndef EVALUATE_H
#define EVALUATE_H

#include "thc.h"

float evaluate_position(const thc::ChessRules &board, bool my_color);

// Static exchange evaluation
int static_exchange_evaluation(thc::ChessRules &board, int square, bool attacker_color);

#endif // EVALUATE_H
