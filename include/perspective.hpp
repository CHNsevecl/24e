#pragma once
#include <opencv4/opencv2/opencv.hpp>
#include <iostream>
#include <unordered_map>
#include <vector>

#define a4_width 210
#define a4_height 297
#define chessboard_width 96
#define chessboard_height 96 
#define gaussian_kernel_size 5

inline std::unordered_map<std::string, int> color_dict{
    {"black",0},
    {"green",1},
    {"blue",2},
};

struct PerspectiveResult {
    cv::Mat warped;
    std::vector<cv::Point> srcPts;
};

std::vector<cv::Point2f> orderPoints(std::vector<cv::Point2f> pts);
PerspectiveResult a4_perspective_transform(const cv::Mat& img, std::string color, int papers_width = a4_width, int papers_height = a4_height);
