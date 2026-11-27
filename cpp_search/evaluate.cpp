#include "evaluate.h"
#include <algorithm>

const int KNIGHT_PST[64] = {
    -5, -4, -3, -3, -3, -3, -4, -5,
    -4, -2,  0,  1,  1,  0, -2, -4,
    -3,  1,  1,  2,  2,  1,  1, -3,
    -3,  0,  2,  3,  3,  2,  0, -3,
    -3,  1,  2,  3,  3,  2,  1, -3,
    -3,  0,  1,  2,  2,  1,  0, -3,
    -4, -2,  0,  0,  0,  0, -2, -4,
    -5, -4, -3, -3, -3, -3, -4, -5,
};

const int BISHOP_PST[64] = {
    -2, -1, -1, -1, -1, -1, -1, -2,
    -1,  1,  0,  0,  0,  0,  1, -1,
    -1,  1,  1,  1,  1,  1,  1, -1,
    -1,  0,  2,  2,  2,  2,  0, -1,
    -1,  1,  1,  2,  2,  1,  1, -1,
    -1,  0,  1,  1,  1,  1,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -2, -1, -1, -1, -1, -1, -1, -2,
};

const int PAWN_PST[64] = {
     0,  0,  0,  0,  0,  0,  0,  0,
     1,  1,  1, -2, -2,  1,  1,  1,
     1, -1, -1,  0,  0, -1, -1,  1,
     0,  0,  0,  2,  2,  0,  0,  0,
     0,  1,  1,  3,  3,  1,  1,  0,
     1,  1,  2,  3,  3,  2,  1,  1,
     5,  5,  5,  5,  5,  5,  5,  5,
     0,  0,  0,  0,  0,  0,  0,  0,
};

const int ROOK_PST[64] = {
     0,  0,  0,  0,  0,  0,  0,  0,
     1,  2,  2,  2,  2,  2,  2,  1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
     0,  0,  0,  1,  1,  0,  0,  0,
};

const int QUEEN_PST[64] = {
    -2, -1, -1, -1, -1, -1, -1, -2,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  1,  1,  1,  1,  0, -1,
    -1,  0,  1,  1,  1,  1,  0, -1,
     0,  0,  1,  1,  1,  1,  0, -1,
    -1,  1,  1,  1,  1,  1,  0, -1,
    -1,  0,  1,  0,  0,  0,  0, -1,
    -2, -1, -1, -1, -1, -1, -1, -2,
};

const int KING_PST_MG[64] = {
     2,  3,  1,  0,  0,  1,  3,  2,
     2,  2,  0, -1, -1,  0,  2,  2,
    -1, -1, -2, -3, -3, -2, -1, -1,
    -3, -4, -4, -5, -5, -4, -4, -3,
    -5, -6, -6, -8, -8, -6, -6, -5,
    -5, -6, -6, -8, -8, -6, -6, -5,
    -5, -6, -6, -8, -8, -6, -6, -5,
    -5, -6, -6, -8, -8, -6, -6, -5,
};

const int KING_PST_EG[64] = {
    -5, -3, -3, -3, -3, -3, -3, -5,
    -3, -1,  0,  0,  0,  0, -1, -3,
    -3,  0,  2,  3,  3,  2,  0, -3,
    -3,  0,  3,  4,  4,  3,  0, -3,
    -3,  0,  3,  4,  4,  3,  0, -3,
    -3,  0,  2,  3,  3,  2,  0, -3,
    -3, -1,  0,  0,  0,  0, -1, -3,
    -5, -3, -3, -3, -3, -3, -3, -5,
};

static uint64_t get_file_mask(int file) {
    return 0x0101010101010101ULL << file;
}

static int count_bits(uint64_t b) {
    int count = 0;
    while (b) {
        b &= b - 1;
        count++;
    }
    return count;
}

static float get_game_phase(const thc::ChessRules &board) {
    int mg_limit = 62;
    int eg_limit = 15;
    int npm = 0;
    for (int i = 0; i < 64; i++) {
        char p = board.squares[i];
        if (p == 'N' || p == 'n') npm += 3;
        if (p == 'B' || p == 'b') npm += 3;
        if (p == 'R' || p == 'r') npm += 5;
        if (p == 'Q' || p == 'q') npm += 9;
    }
    if (npm >= mg_limit) return 0.0f;
    if (npm <= eg_limit) return 1.0f;
    return (float)(mg_limit - npm) / (mg_limit - eg_limit);
}

static uint64_t get_pawns(const thc::ChessRules &board, bool white) {
    uint64_t pawns = 0;
    char target = white ? 'P' : 'p';
    for (int i = 0; i < 64; i++) {
        if (board.squares[i] == target) {
            int pc_sq = (7 - (i / 8)) * 8 + (i % 8);
            pawns |= (1ULL << pc_sq);
        }
    }
    return pawns;
}

static float get_pawn_structure_score(const thc::ChessRules &board, bool color) {
    float score = 0.0f;
    uint64_t pawns = get_pawns(board, color);
    if (!pawns) return 0.0f;
    
    for (int sq = 0; sq < 64; sq++) {
        if (pawns & (1ULL << sq)) {
            int file_idx = sq % 8;
            int rank_idx = sq / 8;
            uint64_t file_mask = get_file_mask(file_idx);
            
            if (count_bits(pawns & file_mask) > 1) score -= 0.5f;
            
            uint64_t adj_files = 0;
            if (file_idx > 0) adj_files |= get_file_mask(file_idx - 1);
            if (file_idx < 7) adj_files |= get_file_mask(file_idx + 1);
            
            if (!(pawns & adj_files)) {
                score -= 0.5f;
            } else {
                bool is_backward = true;
                for (int other_sq = 0; other_sq < 64; other_sq++) {
                    if ((pawns & adj_files) & (1ULL << other_sq)) {
                        int other_rank = other_sq / 8;
                        if ((color && other_rank <= rank_idx) || (!color && other_rank >= rank_idx)) {
                            is_backward = false;
                            break;
                        }
                    }
                }
                if (is_backward) score -= 0.5f;
            }
        }
    }
    return score;
}

int static_exchange_evaluation(thc::ChessRules &board, int square, bool attacker_color) {
    char p = board.squares[square];
    bool is_white = (p >= 'A' && p <= 'Z');
    
    if (p == ' ' || p == '\0') {
        if (square == board.enpassant_target) {
            is_white = !attacker_color;
        } else {
            return 0;
        }
    }
    if (p != ' ' && p != '\0' && is_white == attacker_color) return 0;
    
    thc::ChessRules b = board;
    std::vector<int> values;
    bool current_color = attacker_color;
    
    while (true) {
        b.white = current_color;
        std::vector<thc::Move> moves;
        b.GenLegalMoveList(moves);
        
        thc::Move best_move;
        int lowest_attacker_val = 10000;
        bool found = false;
        
        for (auto &m : moves) {
            if (m.dst == square) {
                char attacker_piece = b.squares[m.src];
                char pt = (char)tolower(attacker_piece);
                int val = 0;
                if (pt == 'p') val = 1;
                else if (pt == 'n' || pt == 'b') val = 3;
                else if (pt == 'r') val = 5;
                else if (pt == 'q') val = 9;
                else if (pt == 'k') val = 100;
                
                if (val < lowest_attacker_val) {
                    lowest_attacker_val = val;
                    best_move = m;
                    found = true;
                }
            }
        }
        
        if (!found) break;
        
        int promo_bonus = 0;
        if (best_move.special == thc::SPECIAL_PROMOTION_QUEEN) promo_bonus = 8;
        else if (best_move.special == thc::SPECIAL_PROMOTION_ROOK) promo_bonus = 4;
        else if (best_move.special == thc::SPECIAL_PROMOTION_BISHOP || best_move.special == thc::SPECIAL_PROMOTION_KNIGHT) promo_bonus = 2;
        
        int target_val = 0;
        if (best_move.special == thc::SPECIAL_WEN_PASSANT || best_move.special == thc::SPECIAL_BEN_PASSANT) {
            target_val = 1;
        } else {
            char target_p = b.squares[square];
            char target_pt = (char)tolower(target_p);
            if (target_pt == 'p') target_val = 1;
            else if (target_pt == 'n' || target_pt == 'b') target_val = 3;
            else if (target_pt == 'r') target_val = 5;
            else if (target_pt == 'q') target_val = 9;
            else if (target_pt == 'k') target_val = 100;
        }
        
        values.push_back(target_val + promo_bonus);
        b.PushMove(best_move);
        current_color = !current_color;
    }
    
    int result = 0;
    for (int i = (int)values.size() - 1; i >= 0; i--) {
        result = std::max(0, values[i] - result);
    }
    
    return result;
}

float evaluate_position(const thc::ChessRules &board, bool my_color) {
    float phase = get_game_phase(board);
    bool enemy_color = !my_color;
    
    int my_mat = 0, enemy_mat = 0;
    int my_pawns = 0, enemy_pawns = 0;
    int my_bishops = 0, enemy_bishops = 0;
    
    float pst_score = 0;
    
    for (int sq = 0; sq < 64; sq++) {
        char p = board.squares[sq];
        if (p == ' ' || p == '\0') continue;
        
        bool is_white = (p >= 'A' && p <= 'Z');
        char pt = (char)tolower(p);
        
        int val = 0;
        const int* table = nullptr;
        
        if (pt == 'p') { val = 1; my_pawns += (is_white == my_color ? 1 : 0); enemy_pawns += (is_white != my_color ? 1 : 0); table = PAWN_PST; }
        else if (pt == 'n') { val = 3; table = KNIGHT_PST; }
        else if (pt == 'b') { val = 3; table = BISHOP_PST; my_bishops += (is_white == my_color ? 1 : 0); enemy_bishops += (is_white != my_color ? 1 : 0); }
        else if (pt == 'r') { val = 5; table = ROOK_PST; }
        else if (pt == 'q') { val = 9; table = QUEEN_PST; }
        
        if (is_white == my_color) my_mat += val;
        else enemy_mat += val;
        
        // PST
        int pc_sq = (7 - (sq / 8)) * 8 + (sq % 8);
        int access_sq = is_white ? pc_sq : (pc_sq ^ 56);
        float bonus = 0;
        
        if (pt == 'k') {
            float bonus_mg = is_white ? KING_PST_MG[pc_sq] : KING_PST_MG[pc_sq ^ 56];
            float bonus_eg = is_white ? KING_PST_EG[pc_sq] : KING_PST_EG[pc_sq ^ 56];
            bonus = bonus_mg * (1.0f - phase) + bonus_eg * phase;
        } else if (table) {
            bonus = table[access_sq];
        }
        
        if (is_white == my_color) pst_score += bonus;
        else pst_score -= bonus;
    }
    
    float mat_diff = my_mat - enemy_mat;
    float pawn_scale = 1.0f + (0.5f * phase);
    mat_diff += (my_pawns - enemy_pawns) * 1.0f * (pawn_scale - 1.0f);
    
    float my_pawn_score = get_pawn_structure_score(board, my_color);
    float enemy_pawn_score = get_pawn_structure_score(board, enemy_color);
    float pawn_score = (my_pawn_score - enemy_pawn_score) * 10.0f;
    
    if (my_bishops >= 2) pst_score += 3;
    if (enemy_bishops >= 2) pst_score -= 3;
    
    return mat_diff * 10.0f + pawn_score + pst_score;
}
