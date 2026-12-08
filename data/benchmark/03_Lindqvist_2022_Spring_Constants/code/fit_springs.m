% Spring constants by least squares: F = k * x + b
load('data/loading.mat');
F = mass_g / 1000 * 9.81;            % newtons
for s = {'A', 'B', 'C'}
    x = eval(['ext_mm_' s{1}]) / 1000;  % metres
    p = polyfit(x, F, 1);
    R2 = 1 - sum((F - polyval(p, x)).^2) / sum((F - mean(F)).^2);
    fprintf('%s: k = %.1f N/m, R2 = %.4f', s{1}, p(1), R2);
end
