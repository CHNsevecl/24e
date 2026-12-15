#ifndef __BOARD_ANALYSE_HPP__
#define __BOARD_ANALYSE_HPP__ 

#include <opencv4/opencv2/opencv.hpp>
#include "perspective.hpp"
#include <vector>

struct chess_point{
    std::vector<cv::Point> white;
    std::vector<cv::Point> black;
};

void anlnayse(cv::Mat img);
chess_point find_chess(cv::Mat img);

#endif